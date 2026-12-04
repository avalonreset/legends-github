#!/usr/bin/env python3
"""Deterministic GitHub Star Lists (UserList) inspection, planning, and sync for legends-github."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from audit_repo import slugify
from cache_state import write_repo_cache
from github_runtime import (
    gh_auth_ok,
    offline_mode,
    repo_slug_from_git,
    run_command,
    safe_local_path,
    valid_owner,
    valid_repo_slug,
)
from runtime_paths import repo_output_dir


LIST_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
GRAPHQL_ID_RE = re.compile(r"^[A-Za-z0-9_=-]{4,128}$")
GRAPHQL_VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
RESERVED_GRAPHQL_VAR_NAMES = frozenset({"query", "operationName"})
MAX_CATALOG_BYTES = 1_000_000
MAX_LIST_PAGES = 10
MAX_ITEM_PAGES = 20

VIEWER_LISTS_QUERY = """
query($listsAfter: String) {
  viewer {
    login
    lists(first: 50, after: $listsAfter) {
      totalCount
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        id
        name
        slug
        description
        isPrivate
        items(first: 100) {
          totalCount
          pageInfo {
            hasNextPage
            endCursor
          }
          nodes {
            ... on Repository {
              id
              name
              nameWithOwner
              description
              url
              stargazerCount
              viewerHasStarred
            }
          }
        }
      }
    }
  }
}
""".strip()

USER_LISTS_QUERY = """
query($login: String!, $listsAfter: String) {
  user(login: $login) {
    login
    lists(first: 50, after: $listsAfter) {
      totalCount
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        id
        name
        slug
        description
        isPrivate
        items(first: 100) {
          totalCount
          pageInfo {
            hasNextPage
            endCursor
          }
          nodes {
            ... on Repository {
              id
              name
              nameWithOwner
              description
              url
              stargazerCount
              viewerHasStarred
            }
          }
        }
      }
    }
  }
}
""".strip()

LIST_ITEMS_PAGE_QUERY = """
query($listId: ID!, $endCursor: String) {
  node(id: $listId) {
    ... on UserList {
      id
      items(first: 100, after: $endCursor) {
        totalCount
        pageInfo {
          hasNextPage
          endCursor
        }
        nodes {
          ... on Repository {
            id
            name
            nameWithOwner
            description
            url
            stargazerCount
            viewerHasStarred
          }
        }
      }
    }
  }
}
""".strip()

CREATE_USER_LIST_MUTATION = """
mutation($name: String!, $description: String, $isPrivate: Boolean!) {
  createUserList(input: {name: $name, description: $description, isPrivate: $isPrivate}) {
    list {
      id
      name
      slug
      description
      isPrivate
    }
  }
}
""".strip()

UPDATE_USER_LIST_MUTATION = """
mutation($listId: ID!, $name: String, $description: String, $isPrivate: Boolean) {
  updateUserList(input: {listId: $listId, name: $name, description: $description, isPrivate: $isPrivate}) {
    list {
      id
      name
      slug
      description
      isPrivate
    }
  }
}
""".strip()

ADD_STAR_MUTATION = """
mutation($starrableId: ID!) {
  addStar(input: {starrableId: $starrableId}) {
    starrable {
      id
      viewerHasStarred
    }
  }
}
""".strip()


def build_update_item_lists_mutation(list_ids: list[str]) -> str:
    """Build a GraphQL mutation for updateUserListsForItem with validated list IDs."""
    validated: list[str] = []
    for raw_id in list_ids:
        clean_id = valid_graphql_id(raw_id)
        if not clean_id:
            raise ValueError(f"Invalid GraphQL list ID: {raw_id!r}")
        validated.append(f'"{clean_id}"')
    joined = ", ".join(validated)
    return (
        "mutation($itemId: ID!) {\n"
        f"  updateUserListsForItem(input: {{itemId: $itemId, listIds: [{joined}]}}) {{\n"
        "    item {\n"
        "      ... on Repository {\n"
        "        id\n"
        "        nameWithOwner\n"
        "      }\n"
        "    }\n"
        "    lists {\n"
        "      id\n"
        "      name\n"
        "      slug\n"
        "    }\n"
        "  }\n"
        "}"
    )


def utcnow_iso() -> str:
    """Return an ISO 8601 UTC timestamp."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def safe_text(value: str | None, fallback: str = "") -> str:
    """Normalize text for compact markdown/report output."""
    cleaned = re.sub(r"\s+", " ", (value or "").strip())
    return cleaned or fallback


def valid_graphql_id(value: str | None) -> str:
    """Return a validated GraphQL node ID or an empty string."""
    if not isinstance(value, str):
        return ""
    cleaned = value.strip()
    if not cleaned or cleaned.startswith("-") or not GRAPHQL_ID_RE.fullmatch(cleaned):
        return ""
    return cleaned


def normalize_list_slug(value: str) -> str:
    """Normalize a list name or slug for comparison."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "").strip().lower()).strip("-")
    return cleaned


def resolve_owner(repo_root: Path, username: str, viewer_login: str = "") -> str:
    """Resolve the target GitHub owner from explicit input, git remote, or viewer."""
    if username.strip():
        explicit = valid_owner(username)
        if not explicit:
            raise ValueError(f"Invalid GitHub username: {username}")
        return explicit
    repo_slug = repo_slug_from_git(repo_root) or ""
    if "/" in repo_slug:
        owner = valid_owner(repo_slug.split("/", 1)[0])
        if owner:
            return owner
    return valid_owner(viewer_login)


def gh_graphql(query: str, variables: dict[str, Any] | None = None, check: bool = False) -> dict[str, Any]:
    """Execute a GitHub GraphQL request via gh api graphql without leaking raw CLI stderr."""
    clean_variables: dict[str, Any] = {}
    for key, val in (variables or {}).items():
        if (
            not isinstance(key, str)
            or key in RESERVED_GRAPHQL_VAR_NAMES
            or not GRAPHQL_VAR_NAME_RE.fullmatch(key)
        ):
            raise ValueError(f"Invalid GraphQL variable name: {key!r}")
        if val is None:
            continue
        clean_variables[key] = val
    if offline_mode() or not gh_auth_ok():
        if check:
            raise RuntimeError("GitHub GraphQL command unavailable in offline or unauthenticated mode")
        return {}
    cmd = ["gh", "api", "graphql", "--hostname", "github.com", "--input", "-"]
    request_body = {"query": query, "variables": clean_variables}
    result = run_command(cmd, check=False, input=json.dumps(request_body))
    if result.returncode != 0:
        if check:
            raise RuntimeError("GitHub GraphQL command failed")
        return {"errors": [{"message": "GraphQL command failed"}]}
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        if check:
            raise RuntimeError("Invalid JSON returned from gh api graphql")
        return {"errors": [{"message": "Invalid JSON returned from gh api graphql"}]}
    if not isinstance(payload, dict):
        if check:
            raise RuntimeError("Unexpected response shape from gh api graphql")
        return {}
    if check and payload.get("errors"):
        raise RuntimeError("GitHub GraphQL response returned errors")
    return payload


def parse_list_items(raw_items: list[Any]) -> list[dict[str, Any]]:
    """Normalize Repository nodes inside a GraphQL UserList items connection."""
    items: list[dict[str, Any]] = []
    for item in raw_items or []:
        if not isinstance(item, dict):
            continue
        repo_slug = valid_repo_slug(str(item.get("nameWithOwner") or ""))
        if not repo_slug:
            continue
        items.append(
            {
                "id": valid_graphql_id(str(item.get("id") or "")),
                "name": safe_text(str(item.get("name") or repo_slug.split("/", 1)[1])),
                "repo": repo_slug,
                "description": safe_text(str(item.get("description") or "")),
                "url": safe_text(str(item.get("url") or f"https://github.com/{repo_slug}")),
                "stars": int(item.get("stargazerCount") or 0),
                "viewer_has_starred": bool(item.get("viewerHasStarred") or False),
            }
        )
    return items


def is_list_truncated(ulist: dict[str, Any]) -> bool:
    """Return True if a parsed UserList has unread items or a total_count mismatch."""
    items = ulist.get("items") or []
    raw_total = ulist.get("total_count")
    total_count = int(raw_total) if raw_total is not None else len(items)
    return bool(ulist.get("has_next_page") or ulist.get("truncated") or total_count > len(items))


def _parse_user_list_node(node: dict[str, Any], owner_login: str) -> tuple[dict[str, Any], str]:
    """Normalize one GraphQL UserList node and return (parsed_list, items_end_cursor)."""
    list_id = valid_graphql_id(str(node.get("id") or ""))
    name = safe_text(str(node.get("name") or ""))
    slug = safe_text(str(node.get("slug") or "")) or normalize_list_slug(name)
    description = safe_text(str(node.get("description") or ""))
    is_private = bool(node.get("isPrivate") or False)
    items_block = node.get("items") or {}
    raw_items = items_block.get("nodes") if isinstance(items_block, dict) else []
    items = parse_list_items(raw_items or [])
    page_info = items_block.get("pageInfo") if isinstance(items_block, dict) and isinstance(items_block.get("pageInfo"), dict) else {}
    has_next_page = bool(page_info.get("hasNextPage") or False)
    end_cursor = str(page_info.get("endCursor") or "").strip()
    total_count = int(
        items_block.get("totalCount")
        if isinstance(items_block, dict) and items_block.get("totalCount") is not None
        else len(items)
    )
    url = f"https://github.com/stars/{owner_login}/lists/{slug}" if owner_login and slug else ""
    parsed = {
        "id": list_id,
        "name": name,
        "slug": slug,
        "description": description,
        "is_private": is_private,
        "total_count": total_count,
        "has_next_page": has_next_page,
        "truncated": bool(has_next_page or total_count > len(items)),
        "url": url,
        "items": items,
    }
    return parsed, end_cursor


def parse_user_lists(nodes: list[dict[str, Any]], owner_login: str) -> list[dict[str, Any]]:
    """Normalize GraphQL UserList nodes."""
    parsed: list[dict[str, Any]] = []
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        entry, _ = _parse_user_list_node(node, owner_login)
        parsed.append(entry)
    return parsed


def _paginate_list_items(
    ulist: dict[str, Any],
    end_cursor: str,
    *,
    max_pages: int = MAX_ITEM_PAGES,
) -> tuple[list[str], list[str]]:
    """Paginate remaining items for one UserList up to max_pages. Returns (warnings, errors)."""
    warnings: list[str] = []
    errors: list[str] = []
    label = ulist.get("name") or ulist.get("slug") or ulist.get("id") or "unknown"
    list_id = valid_graphql_id(str(ulist.get("id") or ""))
    items = list(ulist.get("items") or [])
    seen_keys = {(item.get("id") or str(item.get("repo") or "").lower()) for item in items}
    has_next = bool(ulist.get("has_next_page"))
    cursor = end_cursor
    total_count = int(ulist.get("total_count") if ulist.get("total_count") is not None else len(items))
    pages_fetched = 1

    while has_next and pages_fetched < max_pages:
        if not list_id or not cursor:
            msg = f"Star List '{label}' reported additional item pages without a valid list ID or cursor."
            warnings.append(msg)
            errors.append(msg)
            break
        page_resp = gh_graphql(
            LIST_ITEMS_PAGE_QUERY,
            variables={"listId": list_id, "endCursor": cursor},
            check=False,
        )
        if page_resp.get("errors"):
            msg = f"GitHub GraphQL error while paginating items for Star List '{label}'."
            warnings.append(msg)
            errors.append(msg)
            break
        node_block = (page_resp.get("data") or {}).get("node")
        items_block = node_block.get("items") if isinstance(node_block, dict) else None
        if not isinstance(items_block, dict) or not isinstance(items_block.get("nodes"), list):
            msg = f"GitHub GraphQL returned incomplete item page data for Star List '{label}'."
            warnings.append(msg)
            errors.append(msg)
            break
        for entry in parse_list_items(items_block.get("nodes") or []):
            dedupe_key = entry.get("id") or str(entry.get("repo") or "").lower()
            if dedupe_key and dedupe_key not in seen_keys:
                seen_keys.add(dedupe_key)
                items.append(entry)
        if items_block.get("totalCount") is not None:
            total_count = int(items_block["totalCount"])
        page_info = items_block.get("pageInfo") if isinstance(items_block.get("pageInfo"), dict) else {}
        next_has = bool(page_info.get("hasNextPage") or False)
        next_cursor = str(page_info.get("endCursor") or "").strip()
        pages_fetched += 1
        if next_has and (not next_cursor or next_cursor == cursor):
            msg = f"GitHub GraphQL pagination cursor did not advance for Star List '{label}'."
            warnings.append(msg)
            errors.append(msg)
            has_next = True
            break
        has_next = next_has
        cursor = next_cursor

    ulist["items"] = items
    ulist["total_count"] = max(total_count, len(items))
    ulist["has_next_page"] = bool(has_next)
    ulist["truncated"] = bool(ulist["has_next_page"] or ulist["total_count"] > len(items) or errors)
    if ulist["truncated"]:
        msg = (
            f"Star List '{label}' is truncated ({len(items)}/{ulist['total_count']} items loaded); "
            "apply mode is blocked to prevent silent membership loss."
        )
        warnings.append(msg)
        errors.append(msg)
    return warnings, errors


def _fetch_paginated_lists(
    query: str,
    entity_key: str,
    *,
    base_variables: dict[str, Any] | None = None,
    default_owner: str = "",
) -> tuple[str, list[dict[str, Any]], list[str], list[str]]:
    """Fetch and paginate UserLists and their items. Returns (login, lists, warnings, errors)."""
    warnings: list[str] = []
    errors: list[str] = []
    parsed_with_cursors: list[tuple[dict[str, Any], str]] = []
    seen_lists: set[str] = set()
    resolved_login = ""
    lists_after = ""
    lists_has_next = False
    lists_total_count: int | None = None
    pages_fetched = 0

    while pages_fetched < MAX_LIST_PAGES:
        variables = dict(base_variables or {})
        if lists_after:
            variables["listsAfter"] = lists_after
        resp = gh_graphql(query, variables=variables or None, check=False)
        if resp.get("errors"):
            msg = f"GitHub GraphQL query for {entity_key} Star Lists returned errors; live list state may be incomplete."
            warnings.append(msg)
            errors.append(msg)
            break
        entity = (resp.get("data") or {}).get(entity_key)
        if not isinstance(entity, dict):
            if entity_key == "user" and default_owner:
                msg = f"GitHub user '{default_owner}' was not found or returned no Star Lists data."
            else:
                msg = f"GitHub GraphQL query returned no {entity_key} Star Lists data."
            warnings.append(msg)
            errors.append(msg)
            break
        if not resolved_login:
            resolved_login = valid_owner(str(entity.get("login") or default_owner))
        lists_block = entity.get("lists")
        if not isinstance(lists_block, dict):
            msg = f"GitHub GraphQL query returned incomplete {entity_key} Star Lists metadata."
            warnings.append(msg)
            errors.append(msg)
            break
        if lists_block.get("totalCount") is not None:
            lists_total_count = int(lists_block["totalCount"])
        for node in lists_block.get("nodes") or []:
            if not isinstance(node, dict):
                continue
            entry, items_cursor = _parse_user_list_node(node, resolved_login or default_owner)
            dedupe_key = entry["id"] or entry["slug"] or entry["name"].lower()
            if dedupe_key and dedupe_key in seen_lists:
                continue
            if dedupe_key:
                seen_lists.add(dedupe_key)
            parsed_with_cursors.append((entry, items_cursor))
        page_info = lists_block.get("pageInfo") if isinstance(lists_block.get("pageInfo"), dict) else {}
        next_has = bool(page_info.get("hasNextPage") or False)
        next_cursor = str(page_info.get("endCursor") or "").strip()
        pages_fetched += 1
        if not next_has:
            lists_has_next = False
            break
        if not next_cursor or next_cursor == lists_after or pages_fetched >= MAX_LIST_PAGES:
            lists_has_next = True
            break
        lists_after = next_cursor

    all_lists: list[dict[str, Any]] = []
    for entry, items_cursor in parsed_with_cursors:
        if entry.get("has_next_page") or is_list_truncated(entry):
            item_warnings, item_errors = _paginate_list_items(entry, items_cursor)
            warnings.extend(item_warnings)
            errors.extend(item_errors)
        all_lists.append(entry)

    if lists_has_next or (lists_total_count is not None and lists_total_count > len(all_lists)):
        msg = (
            f"GitHub {entity_key} Star Lists listing is truncated "
            f"({len(all_lists)}/{lists_total_count if lists_total_count is not None else len(all_lists)} lists loaded); "
            "apply mode is blocked to prevent silent membership loss."
        )
        warnings.append(msg)
        errors.append(msg)

    return resolved_login, all_lists, warnings, errors


def fetch_viewer_and_owner_lists(
    username: str = "",
    *,
    strict: bool = False,
) -> tuple[str, list[dict[str, Any]], str, list[dict[str, Any]], list[str]]:
    """Return (viewer_login, viewer_lists, owner_login, owner_lists, warnings)."""
    warnings: list[str] = []
    clean_username = ""
    if username.strip():
        clean_username = valid_owner(username)
        if not clean_username:
            raise ValueError(f"Invalid GitHub username: {username}")
    if offline_mode():
        warnings.append("Offline mode enabled; live GitHub Star Lists were not queried.")
        return "", [], clean_username, [], warnings
    if not gh_auth_ok():
        warnings.append("GitHub CLI is not authenticated; live GitHub Star Lists were not queried.")
        return "", [], clean_username, [], warnings

    viewer_login, viewer_lists, viewer_warnings, viewer_errors = _fetch_paginated_lists(
        VIEWER_LISTS_QUERY,
        "viewer",
    )
    warnings.extend(viewer_warnings)
    if strict and viewer_errors:
        raise RuntimeError(f"Cannot apply GitHub Star List changes: {viewer_errors[0]}")

    target_owner = clean_username or viewer_login
    if not target_owner or (viewer_login and target_owner.lower() == viewer_login.lower()):
        return viewer_login, viewer_lists, viewer_login, viewer_lists, warnings

    resolved_owner, owner_lists, user_warnings, user_errors = _fetch_paginated_lists(
        USER_LISTS_QUERY,
        "user",
        base_variables={"login": target_owner},
        default_owner=target_owner,
    )
    warnings.extend(user_warnings)
    if strict and user_errors:
        raise RuntimeError(f"Cannot apply GitHub Star List changes: {user_errors[0]}")
    return viewer_login, viewer_lists, resolved_owner or target_owner, owner_lists, warnings


def fetch_owner_public_repos(owner: str) -> list[dict[str, Any]]:
    """Fetch public repositories for an owner with GraphQL IDs and star status."""
    clean_owner = valid_owner(owner)
    if not clean_owner or offline_mode() or not gh_auth_ok():
        return []
    fields = "id,name,nameWithOwner,description,url,stargazerCount,viewerHasStarred,isArchived"
    result = run_command(
        ["gh", "repo", "list", "--visibility", "public", "--limit", "100", "--json", fields, "--", clean_owner],
        check=False,
    )
    if result.returncode != 0:
        return []
    try:
        rows = json.loads(result.stdout)
    except json.JSONDecodeError:
        return []
    if not isinstance(rows, list):
        return []
    repos: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        slug = valid_repo_slug(str(row.get("nameWithOwner") or ""))
        if not slug:
            continue
        repos.append(
            {
                "id": valid_graphql_id(str(row.get("id") or "")),
                "name": safe_text(str(row.get("name") or slug.split("/", 1)[1])),
                "repo": slug,
                "description": safe_text(str(row.get("description") or "")),
                "url": safe_text(str(row.get("url") or f"https://github.com/{slug}")),
                "stars": int(row.get("stargazerCount") or 0),
                "viewer_has_starred": bool(row.get("viewerHasStarred") or False),
                "is_archived": bool(row.get("isArchived") or False),
            }
        )
    return repos


def fetch_single_repo_node(repo_slug: str) -> dict[str, Any] | None:
    """Fetch one repository's GraphQL ID and star metadata via gh repo view."""
    slug = valid_repo_slug(repo_slug)
    if not slug or offline_mode() or not gh_auth_ok():
        return None
    fields = "id,name,nameWithOwner,description,url,stargazerCount,viewerHasStarred,isArchived"
    result = run_command(["gh", "repo", "view", "--json", fields, "--", slug], check=False)
    if result.returncode != 0:
        return None
    try:
        row = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(row, dict):
        return None
    resolved_slug = valid_repo_slug(str(row.get("nameWithOwner") or slug))
    if not resolved_slug:
        return None
    return {
        "id": valid_graphql_id(str(row.get("id") or "")),
        "name": safe_text(str(row.get("name") or resolved_slug.split("/", 1)[1])),
        "repo": resolved_slug,
        "description": safe_text(str(row.get("description") or "")),
        "url": safe_text(str(row.get("url") or f"https://github.com/{resolved_slug}")),
        "stars": int(row.get("stargazerCount") or 0),
        "viewer_has_starred": bool(row.get("viewerHasStarred") or False),
        "is_archived": bool(row.get("isArchived") or False),
    }


def normalize_repo_arg(raw: str, default_owner: str) -> str:
    """Resolve an explicit --repo argument to OWNER/REPO."""
    cleaned = (raw or "").strip()
    if "/" not in cleaned and default_owner:
        cleaned = f"{default_owner}/{cleaned}"
    return valid_repo_slug(cleaned)


def match_target_list(lists: list[dict[str, Any]], target_name: str) -> dict[str, Any] | None:
    """Find an existing UserList by exact name or normalized slug."""
    if not target_name.strip():
        return None
    want_slug = normalize_list_slug(target_name)
    want_lower = target_name.strip().lower()
    for entry in lists:
        if entry["name"].lower() == want_lower or entry["slug"].lower() == want_slug:
            return entry
    return None


def load_catalog_repo_slugs(repo_root: Path, owner: str) -> list[str]:
    """Load canonical ecosystem repo slugs from cto_legends/catalog.json if present."""
    try:
        safe_root = safe_local_path(repo_root)
        catalog_path = safe_local_path(safe_root / "cto_legends" / "catalog.json", root=safe_root)
        if not catalog_path.is_file():
            return []
        if catalog_path.stat().st_size > MAX_CATALOG_BYTES:
            return []
        raw = catalog_path.read_bytes()
        if len(raw) > MAX_CATALOG_BYTES:
            return []
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    if not isinstance(data, dict):
        return []
    modules = data.get("modules")
    if not isinstance(modules, dict):
        return []
    clean_owner = valid_owner(owner) or valid_owner(str(data.get("owner") or ""))
    slugs: list[str] = []
    router_slug = valid_repo_slug(str(data.get("router_repo") or "")) or (
        valid_repo_slug(f"{clean_owner}/cto-legends") if clean_owner else ""
    )
    if router_slug:
        slugs.append(router_slug)
    for mod_id, mod_info in modules.items():
        repo_slug = ""
        if isinstance(mod_info, dict):
            source_repo = str(mod_info.get("repo") or mod_info.get("repository") or "")
            repo_slug = valid_repo_slug(source_repo)
        if not repo_slug and clean_owner:
            repo_slug = valid_repo_slug(f"{clean_owner}/{mod_id}")
        if repo_slug and repo_slug not in slugs:
            slugs.append(repo_slug)
    return slugs


def build_existing_membership_map(viewer_lists: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Map lowercase OWNER/REPO to the ordered list of UserList IDs it belongs to."""
    membership: dict[str, list[str]] = {}
    for ulist in viewer_lists:
        list_id = ulist.get("id") or ""
        if not list_id:
            continue
        for item in ulist.get("items") or []:
            key = str(item.get("repo") or "").lower()
            if not key:
                continue
            bucket = membership.setdefault(key, [])
            if list_id not in bucket:
                bucket.append(list_id)
    return membership


def resolve_desired_repos(
    owner: str,
    explicit_repos: list[str],
    prefixes: list[str],
    excludes: list[str],
    known_repos_by_slug: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Resolve the ordered list of desired repositories and any resolution warnings."""
    warnings: list[str] = []
    exclude_set = {item.strip().lower() for item in (excludes or []) if item and item.strip()}
    clean_prefixes = [p.strip().lower() for p in (prefixes or []) if p and p.strip()]

    desired_slugs: list[str] = []
    seen: set[str] = set()

    for raw in explicit_repos or []:
        slug = normalize_repo_arg(raw, owner)
        if not slug:
            warnings.append(f"Ignored invalid repository identifier: {raw}")
            continue
        short_name = slug.split("/", 1)[1].lower()
        if slug.lower() in exclude_set or short_name in exclude_set:
            continue
        if slug.lower() not in seen:
            seen.add(slug.lower())
            desired_slugs.append(slug)

    if clean_prefixes or (not desired_slugs and exclude_set):
        owner_repos = fetch_owner_public_repos(owner)
        for repo in owner_repos:
            known_repos_by_slug.setdefault(repo["repo"].lower(), repo)
        for repo in owner_repos:
            if repo.get("is_archived"):
                continue
            slug = repo["repo"]
            short_name = repo["name"].lower()
            if slug.lower() in exclude_set or short_name in exclude_set:
                continue
            if clean_prefixes and not any(short_name.startswith(pref) or short_name == pref for pref in clean_prefixes):
                continue
            if slug.lower() not in seen:
                seen.add(slug.lower())
                desired_slugs.append(slug)

    resolved: list[dict[str, Any]] = []
    for slug in desired_slugs:
        info = known_repos_by_slug.get(slug.lower())
        if info is None or not info.get("id"):
            fetched = fetch_single_repo_node(slug)
            if fetched is not None:
                info = fetched
                known_repos_by_slug[slug.lower()] = fetched
        if info is None:
            info = {
                "id": "",
                "name": slug.split("/", 1)[1],
                "repo": slug,
                "description": "",
                "url": f"https://github.com/{slug}",
                "stars": 0,
                "viewer_has_starred": False,
                "is_archived": False,
            }
            if gh_auth_ok() and not offline_mode():
                warnings.append(f"Could not resolve live GitHub repository node for {slug}.")
        resolved.append(info)

    return resolved, warnings


@dataclass
class ListsBundle:
    """Structured output for the lists workflow."""

    lists_data: dict[str, Any]
    report_markdown: str


def build_lists_report(payload: dict[str, Any]) -> str:
    """Render a deterministic Markdown report for GitHub Star Lists."""
    lines = [
        "# GitHub Star Lists Report",
        "",
        f"- **Owner:** {payload['owner'] or 'unknown'}",
        f"- **Viewer:** {payload['viewer'] or 'unauthenticated'}",
        f"- **Mode:** {payload['mode']}",
        f"- **Applied:** {payload['applied']}",
        f"- **Total Lists:** {len(payload['lists'])}",
        "",
        "## Existing Star Lists",
        "",
        "| List | Slug | Visibility | Items | Description |",
        "|------|------|------------|------:|-------------|",
    ]
    if payload["lists"]:
        for ulist in payload["lists"]:
            vis = "Private" if ulist["is_private"] else "Public"
            desc = ulist["description"].replace("|", "\\|") if ulist["description"] else "-"
            lines.append(
                f"| [{ulist['name']}]({ulist['url'] or '#'}) | `{ulist['slug']}` | {vis} | {ulist['total_count']} | {desc} |"
            )
    else:
        lines.append("| None | - | - | 0 | No GitHub Star Lists found |")

    target = payload.get("target_list")
    if target and target.get("name"):
        lines.extend(
            [
                "",
                f"## Target List Plan: `{target['name']}`",
                "",
                f"- **Action:** {target['action']}",
                f"- **List ID:** `{target['id'] or 'pending_creation'}`",
                f"- **URL:** {target['url'] or 'pending'}",
                f"- **Desired Repositories:** {len(target['desired_repos'])}",
                f"- **Missing from List:** {len(target['repos_to_add'])}",
                f"- **To Star First:** {len(target['repos_to_star'])}",
                f"- **To Remove (--exact):** {len(target['repos_to_remove'])}",
                f"- **Order Sync (--reorder):** {target['reorder_requested']}",
                "",
                "### Desired Ecosystem Repositories (Top-to-Bottom Display Order)",
                "",
                "| # | Repository | Starred | Currently in List | Status |",
                "|---:|------------|---------|-------------------|--------|",
            ]
        )
        current_set = {r.lower() for r in target.get("current_repos", [])}
        for idx, repo in enumerate(target["desired_repos"], start=1):
            in_list = repo["repo"].lower() in current_set
            starred = "Yes" if repo.get("viewer_has_starred") else "No (will star)"
            status = "Present" if in_list else "Add to list"
            lines.append(f"| {idx} | [{repo['repo']}]({repo['url']}) | {starred} | {'Yes' if in_list else 'No'} | {status} |")

    if payload.get("warnings"):
        lines.extend(["", "## Warnings", ""])
        for warning in payload["warnings"]:
            lines.append(f"- {warning}")

    if payload.get("blocked"):
        lines.extend(["", "## Blocked", ""])
        for item in payload["blocked"]:
            lines.append(f"- {item}")

    lines.append("")
    return "\n".join(lines)


def run_lists(
    repo_root: Path,
    username: str = "",
    name: str = "",
    description: str = "",
    private: bool = False,
    repos: list[str] | None = None,
    prefixes: list[str] | None = None,
    excludes: list[str] | None = None,
    from_catalog: bool = False,
    exact: bool = False,
    star_missing: bool = True,
    reorder: bool = False,
    apply: bool = False,
) -> ListsBundle:
    """Inspect, plan, and optionally synchronize a GitHub Star List."""
    repo_root = safe_local_path(repo_root)
    if username.strip():
        checked_username = valid_owner(username)
        if not checked_username:
            raise ValueError(f"Invalid GitHub username: {username}")
        username = checked_username

    if apply:
        viewer_login, viewer_lists, owner_login, owner_lists, warnings = fetch_viewer_and_owner_lists(username, strict=True)
    else:
        viewer_login, viewer_lists, owner_login, owner_lists, warnings = fetch_viewer_and_owner_lists(username)
    resolved_owner = resolve_owner(repo_root, owner_login or username, viewer_login)
    truncated_viewer_lists = [
        str(u.get("name") or u.get("slug") or u.get("id") or "unknown")
        for u in viewer_lists
        if is_list_truncated(u)
    ]
    has_read_error = any(
        "GraphQL" in w or "truncated" in w.lower() or "was not found" in w
        for w in warnings
    )
    can_mutate = bool(
        viewer_login
        and (not resolved_owner or resolved_owner.lower() == viewer_login.lower())
        and not offline_mode()
        and not truncated_viewer_lists
        and not has_read_error
    )

    effective_repos = list(repos or [])
    if from_catalog:
        catalog_slugs = load_catalog_repo_slugs(repo_root, resolved_owner)
        if catalog_slugs:
            for slug in catalog_slugs:
                if slug not in effective_repos:
                    effective_repos.append(slug)
        else:
            warnings.append(f"No cto_legends/catalog.json found under {repo_root}; --from-catalog added no repositories.")

    known_repos: dict[str, dict[str, Any]] = {}
    for ulist in viewer_lists + owner_lists:
        for item in ulist.get("items") or []:
            slug = str(item.get("repo") or "").lower()
            if slug:
                known_repos.setdefault(slug, dict(item))

    if effective_repos or prefixes:
        for repo in fetch_owner_public_repos(resolved_owner):
            known_repos.setdefault(repo["repo"].lower(), repo)

    desired_repos, resolve_warnings = resolve_desired_repos(
        resolved_owner,
        effective_repos,
        prefixes or [],
        excludes or [],
        known_repos,
    )
    warnings.extend(resolve_warnings)

    membership_map = build_existing_membership_map(viewer_lists)
    existing_target = match_target_list(viewer_lists if can_mutate else owner_lists, name) if name else None

    target_summary: dict[str, Any] | None = None
    planned_mutations: list[dict[str, Any]] = []
    blocked: list[str] = []
    actions_executed: list[dict[str, Any]] = []
    applied = False

    if name.strip():
        clean_name = name.strip()
        clean_desc = description.strip() if description is not None else ""
        effective_private = bool(private or (existing_target and existing_target["is_private"]))
        list_id = existing_target["id"] if existing_target else ""
        list_slug = existing_target["slug"] if existing_target else normalize_list_slug(clean_name)
        current_items = existing_target["items"] if existing_target else []
        current_repos = [item["repo"] for item in current_items]
        current_set = {r.lower() for r in current_repos}
        desired_slugs = [r["repo"] for r in desired_repos]
        desired_set = {r.lower() for r in desired_slugs}

        if existing_target is None:
            list_action = "create"
            planned_mutations.append(
                {
                    "step": "createUserList",
                    "name": clean_name,
                    "description": clean_desc,
                    "is_private": effective_private,
                }
            )
        elif (clean_desc and clean_desc != existing_target["description"]) or (
            effective_private != bool(existing_target["is_private"])
        ):
            list_action = "update"
            planned_mutations.append(
                {
                    "step": "updateUserList",
                    "list_id": list_id,
                    "name": clean_name,
                    "description": clean_desc or existing_target["description"],
                    "is_private": effective_private,
                }
            )
        else:
            list_action = "sync"

        repos_to_star = [
            r["repo"]
            for r in desired_repos
            if star_missing and not r.get("viewer_has_starred")
        ]
        repos_to_add = [
            r["repo"]
            for r in desired_repos
            if r["repo"].lower() not in current_set
        ]
        repos_to_remove = [
            r
            for r in current_repos
            if exact and r.lower() not in desired_set
        ]

        current_desired_subseq = [r.lower() for r in current_repos if r.lower() in desired_set]
        order_matches = current_desired_subseq == [r.lower() for r in desired_slugs]
        needs_reorder = bool(reorder and desired_repos and not order_matches)

        for r in desired_repos:
            if r["repo"] in repos_to_star:
                planned_mutations.append(
                    {
                        "step": "addStar",
                        "repo": r["repo"],
                        "item_id": r.get("id") or "",
                    }
                )

        for r_slug in repos_to_remove:
            planned_mutations.append(
                {
                    "step": "removeFromTargetList",
                    "repo": r_slug,
                }
            )

        add_sequence = list(desired_repos) if needs_reorder else [
            r for r in desired_repos if r["repo"].lower() not in current_set
        ]
        if needs_reorder:
            for r in desired_repos:
                if r["repo"].lower() in current_set:
                    planned_mutations.append(
                        {
                            "step": "resetForReorder",
                            "repo": r["repo"],
                            "item_id": r.get("id") or "",
                        }
                    )
        for r in add_sequence:
            planned_mutations.append(
                {
                    "step": "addToTargetList",
                    "repo": r["repo"],
                    "item_id": r.get("id") or "",
                }
            )

        if truncated_viewer_lists and planned_mutations:
            blocked.append(
                "Viewer Star Lists are truncated "
                f"({', '.join(truncated_viewer_lists)}); --apply is blocked to prevent silent membership loss."
            )
        elif not can_mutate and planned_mutations:
            blocked.append("GitHub CLI authentication is missing, offline, incomplete, or does not match the target list owner.")

        if apply:
            if truncated_viewer_lists:
                raise RuntimeError(
                    "Cannot apply GitHub Star List changes: viewer Star Lists remain truncated "
                    f"({', '.join(truncated_viewer_lists)})."
                )
            if has_read_error:
                raise RuntimeError("Cannot apply GitHub Star List changes: GraphQL read errors prevented verifying full list state.")
            if not can_mutate:
                raise RuntimeError("Cannot apply GitHub Star List changes: unauthenticated, offline, or owner mismatch.")
            unresolved = [r["repo"] for r in desired_repos if not r.get("id")]
            if unresolved:
                raise RuntimeError(f"Cannot apply list sync; unresolved repository GraphQL IDs: {', '.join(unresolved)}")

            if list_action == "create":
                create_resp = gh_graphql(
                    CREATE_USER_LIST_MUTATION,
                    variables={
                        "name": clean_name,
                        "description": clean_desc,
                        "isPrivate": effective_private,
                    },
                    check=True,
                )
                created_node = (((create_resp.get("data") or {}).get("createUserList")) or {}).get("list") or {}
                list_id = valid_graphql_id(str(created_node.get("id") or ""))
                list_slug = safe_text(str(created_node.get("slug") or list_slug))
                if not list_id:
                    raise RuntimeError(f"Failed to create GitHub Star List '{clean_name}'")
                actions_executed.append({"step": "createUserList", "list_id": list_id, "slug": list_slug})
            elif list_action == "update" and list_id:
                gh_graphql(
                    UPDATE_USER_LIST_MUTATION,
                    variables={
                        "listId": list_id,
                        "name": clean_name,
                        "description": clean_desc or existing_target["description"],
                        "isPrivate": effective_private,
                    },
                    check=True,
                )
                actions_executed.append({"step": "updateUserList", "list_id": list_id})

            for r in desired_repos:
                if star_missing and not r.get("viewer_has_starred"):
                    gh_graphql(ADD_STAR_MUTATION, variables={"starrableId": r["id"]}, check=True)
                    r["viewer_has_starred"] = True
                    actions_executed.append({"step": "addStar", "repo": r["repo"], "item_id": r["id"]})

            for r_slug in repos_to_remove:
                item_info = known_repos.get(r_slug.lower())
                if not item_info or not item_info.get("id"):
                    continue
                kept_lists = [lid for lid in membership_map.get(r_slug.lower(), []) if lid != list_id]
                gh_graphql(
                    build_update_item_lists_mutation(kept_lists),
                    variables={"itemId": item_info["id"]},
                    check=True,
                )
                membership_map[r_slug.lower()] = kept_lists
                actions_executed.append({"step": "removeFromTargetList", "repo": r_slug, "list_ids": kept_lists})

            if needs_reorder:
                for r in desired_repos:
                    key = r["repo"].lower()
                    if key in current_set:
                        other_lists = [lid for lid in membership_map.get(key, []) if lid != list_id]
                        gh_graphql(
                            build_update_item_lists_mutation(other_lists),
                            variables={"itemId": r["id"]},
                            check=True,
                        )
                        membership_map[key] = other_lists
                        actions_executed.append({"step": "resetForReorder", "repo": r["repo"]})

            for r in add_sequence:
                key = r["repo"].lower()
                next_lists = list(membership_map.get(key, []))
                if list_id not in next_lists:
                    next_lists.append(list_id)
                gh_graphql(
                    build_update_item_lists_mutation(next_lists),
                    variables={"itemId": r["id"]},
                    check=True,
                )
                membership_map[key] = next_lists
                actions_executed.append({"step": "addToTargetList", "repo": r["repo"], "list_ids": next_lists})

            applied = True
            viewer_login, viewer_lists, owner_login, owner_lists, post_warnings = fetch_viewer_and_owner_lists(username)
            warnings.extend(post_warnings)
            existing_target = match_target_list(viewer_lists, clean_name)
            if existing_target:
                current_repos = [item["repo"] for item in existing_target["items"]]
                list_id = existing_target["id"]
                list_slug = existing_target["slug"]

        target_summary = {
            "id": list_id,
            "name": clean_name,
            "slug": list_slug,
            "description": clean_desc or (existing_target["description"] if existing_target else ""),
            "is_private": bool(existing_target["is_private"]) if (applied and existing_target) else effective_private,
            "url": f"https://github.com/stars/{viewer_login or resolved_owner}/lists/{list_slug}"
            if (viewer_login or resolved_owner) and list_slug
            else "",
            "action": list_action,
            "desired_repos": desired_repos,
            "current_repos": current_repos,
            "repos_to_star": repos_to_star,
            "repos_to_add": repos_to_add,
            "repos_to_remove": repos_to_remove,
            "reorder_requested": bool(reorder),
            "order_matches": bool(
                [r.lower() for r in current_repos] == [r["repo"].lower() for r in desired_repos]
                if desired_repos
                else True
            ),
        }

    active_lists = viewer_lists if (viewer_login and (not resolved_owner or resolved_owner.lower() == viewer_login.lower())) else owner_lists
    payload = {
        "cache_type": "lists-data",
        "timestamp": utcnow_iso(),
        "mode": "apply" if applied else "plan",
        "applied": applied,
        "owner": resolved_owner,
        "viewer": viewer_login,
        "lists": active_lists,
        "target_list": target_summary,
        "planned_mutations": planned_mutations,
        "actions_executed": actions_executed,
        "warnings": warnings,
        "blocked": blocked,
    }
    report_md = build_lists_report(payload)
    return ListsBundle(lists_data=payload, report_markdown=report_md)


def write_lists_artifacts(repo_root: Path, bundle: ListsBundle) -> dict[str, str]:
    """Write lists cache and report artifacts."""
    owner_slug = slugify(bundle.lists_data.get("owner") or repo_root.name)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_dir = safe_local_path(repo_output_dir(repo_root) / f"lists-{owner_slug}-{timestamp}")
    out_dir.mkdir(parents=True, exist_ok=True)

    cache_path = write_repo_cache(repo_root, "lists-data.json", bundle.lists_data)
    report_path = safe_local_path(out_dir / "LISTS-REPORT.md", root=out_dir)
    report_path.write_text(bundle.report_markdown, encoding="utf-8")
    summary_path = safe_local_path(out_dir / "LISTS-SUMMARY.json", root=out_dir)
    summary_path.write_text(
        json.dumps(
            {
                "lists_cache_path": str(cache_path),
                "mode": bundle.lists_data["mode"],
                "applied": bundle.lists_data["applied"],
                "owner": bundle.lists_data["owner"],
                "total_lists": len(bundle.lists_data["lists"]),
                "target_list": bundle.lists_data["target_list"],
                "actions_executed_count": len(bundle.lists_data["actions_executed"]),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "output_dir": str(out_dir),
        "lists_cache": str(cache_path),
        "report": str(report_path),
        "summary_json": str(summary_path),
    }
