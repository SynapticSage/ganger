"""
MCP tools for Ganger.

Defines all MCP tools that expose Ganger functionality to LLMs.

Modified: 2025-11-07
"""

import asyncio
from datetime import datetime
from typing import Any, Dict, List
from mcp.server import Server
from mcp.types import Tool, TextContent

from ganger.core.exceptions import CacheError, GangerError
from ganger.core.folder_tree import ancestors_of


async def _cache_info(cache: Any, source: str) -> Dict[str, Any]:
    """Coverage/freshness of the local starred-repo snapshot, so a caller can spot cold data.

    ``synced_at``/``age_seconds`` describe the last recorded sync. A missing sync
    time counts as stale here, although ``cache.get_starred_repos`` trusts the
    cache in that case; the signal errs toward warning the caller.
    """
    state = await cache.get_starred_sync_state()
    synced_at = state["updated_at"]
    age = None if synced_at is None else int((datetime.now() - synced_at).total_seconds())
    return {
        "source": source,  # where THIS result came from: "cache" or "github"
        "synced_at": synced_at.isoformat() if synced_at else None,
        "age_seconds": age,
        # A live GitHub result is never stale; cached data is stale past the TTL,
        # when freshness is unknown, or when the last sync did not finish
        # (updated_at is stamped at the start of every refresh, even a failed one).
        "stale": source == "cache"
        and (age is None or age > cache.ttl_seconds or not state["complete"]),
        "complete": state["complete"],
        "cached_count": state["cached_count"],
        "total_count": state["total_count"],
    }


def register_tools(server: Server, ganger_server: Any) -> None:
    """
    Register all Ganger MCP tools with the server.

    Args:
        server: MCP Server instance
        ganger_server: GangerMCPServer instance with initialized components
    """

    # ==================== Repository Tools ====================

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        """List all available tools."""
        return [
            Tool(
                name="list_starred_repos",
                description="Get all starred repositories for the authenticated user. Returns a list of repos with metadata.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "use_cache": {
                            "type": "boolean",
                            "description": "Use cached data if available (default: true)",
                            "default": True,
                        },
                        "max_count": {
                            "type": "integer",
                            "description": "Maximum number of repos to return (optional)",
                        },
                    },
                },
            ),
            Tool(
                name="get_repo_details",
                description="Get detailed information about a specific repository including README.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "full_name": {
                            "type": "string",
                            "description": "Repository full name (e.g., 'octocat/Hello-World')",
                        },
                    },
                    "required": ["full_name"],
                },
            ),
            Tool(
                name="star_repository",
                description="Star a repository on GitHub.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "full_name": {
                            "type": "string",
                            "description": "Repository full name (e.g., 'octocat/Hello-World')",
                        },
                    },
                    "required": ["full_name"],
                },
            ),
            Tool(
                name="unstar_repository",
                description="Unstar a repository on GitHub.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "full_name": {
                            "type": "string",
                            "description": "Repository full name (e.g., 'octocat/Hello-World')",
                        },
                    },
                    "required": ["full_name"],
                },
            ),
            Tool(
                name="search_repositories",
                description="Search for repositories on GitHub (not limited to starred repos).",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Search query (e.g., 'language:python stars:>1000')",
                        },
                        "max_results": {
                            "type": "integer",
                            "description": "Maximum number of results (default: 30)",
                            "default": 30,
                        },
                    },
                    "required": ["query"],
                },
            ),
            # ==================== Folder Tools ====================
            Tool(
                name="list_folders",
                description=(
                    "Get all virtual folders for organizing starred repos. Each folder has "
                    "parent_id (null = top level) and path, the list of folder names from "
                    "the top level down to the folder itself."
                ),
                inputSchema={"type": "object", "properties": {}},
            ),
            Tool(
                name="create_virtual_folder",
                description="Create a new virtual folder with optional auto-tagging.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Folder name",
                        },
                        "auto_tags": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Tags for auto-matching repos (e.g., ['python', 'ml'])",
                        },
                        "description": {
                            "type": "string",
                            "description": "Optional folder description",
                        },
                    },
                    "required": ["name"],
                },
            ),
            Tool(
                name="delete_virtual_folder",
                description="Delete a virtual folder (repos are not deleted). A folder that still holds repos or has sub-folders is refused.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "folder_id": {
                            "type": "string",
                            "description": "Folder ID to delete",
                        },
                    },
                    "required": ["folder_id"],
                },
            ),
            Tool(
                name="get_folder_repos",
                description="Get all repositories in a virtual folder.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "folder_id": {
                            "type": "string",
                            "description": "Folder ID",
                        },
                    },
                    "required": ["folder_id"],
                },
            ),
            # ==================== Repo-Folder Operations ====================
            Tool(
                name="add_repo_to_folder",
                description="Add a repository to a virtual folder.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "repo_id": {
                            "type": "string",
                            "description": "Repository ID",
                        },
                        "folder_id": {
                            "type": "string",
                            "description": "Folder ID",
                        },
                    },
                    "required": ["repo_id", "folder_id"],
                },
            ),
            Tool(
                name="remove_repo_from_folder",
                description="Remove a repository from a virtual folder.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "repo_id": {
                            "type": "string",
                            "description": "Repository ID",
                        },
                        "folder_id": {
                            "type": "string",
                            "description": "Folder ID",
                        },
                    },
                    "required": ["repo_id", "folder_id"],
                },
            ),
            Tool(
                name="move_repo_to_folder",
                description="Move a repository from one folder to another.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "repo_id": {
                            "type": "string",
                            "description": "Repository ID",
                        },
                        "from_folder_id": {
                            "type": "string",
                            "description": "Source folder ID",
                        },
                        "to_folder_id": {
                            "type": "string",
                            "description": "Destination folder ID",
                        },
                    },
                    "required": ["repo_id", "from_folder_id", "to_folder_id"],
                },
            ),
            # ==================== Auto-Categorization Tools ====================
            Tool(
                name="auto_categorize_all",
                description="Auto-categorize all starred repos into folders based on tags and topics.",
                inputSchema={"type": "object", "properties": {}},
            ),
            Tool(
                name="suggest_folders_for_repo",
                description="Suggest folders for a repository based on its topics and language.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "repo_id": {
                            "type": "string",
                            "description": "Repository ID",
                        },
                    },
                    "required": ["repo_id"],
                },
            ),
            # ==================== Statistics Tools ====================
            Tool(
                name="get_folder_stats",
                description="Get statistics for a folder (repo count, stars, languages).",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "folder_id": {
                            "type": "string",
                            "description": "Folder ID",
                        },
                    },
                    "required": ["folder_id"],
                },
            ),
            Tool(
                name="get_cache_stats",
                description="Get cache statistics (repo count, folder count, cache age). 'cache.synced_at' is the last sync-state write, not necessarily a finished sync: check 'cache.complete'. 'oldest_cache' is only the oldest row write.",
                inputSchema={"type": "object", "properties": {}},
            ),
        ]

    # ==================== Tool Implementations ====================

    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> list[TextContent]:
        """Handle tool calls."""
        try:
            result = await _handle_tool_call(name, arguments, ganger_server)
            return [TextContent(type="text", text=str(result))]
        except GangerError as e:
            return [TextContent(type="text", text=f"Error: {str(e)}")]
        except Exception as e:
            return [TextContent(type="text", text=f"Unexpected error: {str(e)}")]


async def _handle_tool_call(
    name: str, arguments: dict, ganger_server: Any
) -> Dict[str, Any]:
    """
    Handle individual tool calls.

    Args:
        name: Tool name
        arguments: Tool arguments
        ganger_server: GangerMCPServer instance

    Returns:
        Tool result as dictionary
    """
    github = ganger_server.github_client
    folder_mgr = ganger_server.folder_manager
    cache = ganger_server.cache

    # Repository tools
    if name == "list_starred_repos":
        use_cache = arguments.get("use_cache", True)
        max_count = arguments.get("max_count")

        source = "cache"
        if use_cache:
            repos = await cache.get_starred_repos()
            if repos is None:
                source = "github"
                # Cache miss, fetch from GitHub (run in thread to avoid blocking)
                repos = await asyncio.to_thread(
                    github.get_starred_repos, max_count=max_count
                )
                if max_count is None:
                    await cache.set_starred_repos(repos)
            elif max_count is not None:
                repos = repos[:max_count]
        else:
            source = "github"
            # Force refresh from GitHub (run in thread to avoid blocking)
            repos = await asyncio.to_thread(
                github.get_starred_repos, max_count=max_count
            )
            if max_count is None:
                await cache.set_starred_repos(repos)

        return {
            "count": len(repos),
            "repos": [
                {
                    "id": r.id,
                    "full_name": r.full_name,
                    "description": r.description,
                    "stars": r.stars_count,
                    "language": r.language,
                    "topics": r.topics,
                    "url": r.url,
                }
                for r in repos
            ],
            "cache": await _cache_info(cache, source),
        }

    elif name == "get_repo_details":
        full_name = arguments["full_name"]
        # Run blocking API calls in thread pool
        repo = await asyncio.to_thread(github.get_repo, full_name)
        metadata = await asyncio.to_thread(github.get_readme, full_name)

        # Cache metadata
        if metadata:
            await cache.set_repo_metadata(metadata)

        return {
            "repo": repo.to_dict(),
            "readme": metadata.readme_content if metadata else None,
            "has_issues": metadata.has_issues if metadata else None,
            "open_issues": metadata.open_issues_count if metadata else None,
        }

    elif name == "star_repository":
        full_name = arguments["full_name"]
        await asyncio.to_thread(github.star_repo, full_name)
        return {"success": True, "message": f"Starred {full_name}"}

    elif name == "unstar_repository":
        full_name = arguments["full_name"]
        await asyncio.to_thread(github.unstar_repo, full_name)
        return {"success": True, "message": f"Unstarred {full_name}"}

    elif name == "search_repositories":
        query = arguments["query"]
        max_results = arguments.get("max_results", 30)
        # Run blocking search in thread pool
        repos = await asyncio.to_thread(github.search_repos, query, max_results)

        return {
            "count": len(repos),
            "repos": [{"full_name": r.full_name, "stars": r.stars_count} for r in repos],
        }

    # Folder tools
    elif name == "list_folders":
        folders = await folder_mgr.get_all_folders()
        try:
            # A list, not a "/"-joined string: names may contain "/".
            paths = {
                f.id: [a.name for a in ancestors_of(folders, f.id)] + [f.name]
                for f in folders
            }
        except (KeyError, ValueError) as e:
            # Startup repair fixes parents; this is a hand edit made since then.
            raise CacheError(
                f"Malformed folder tree (dangling parent or cycle): {e}. "
                "Restart the server to run the folder repair pass."
            ) from e
        return {
            "count": len(folders),
            "folders": [
                {
                    "id": f.id,
                    "name": f.name,
                    "auto_tags": f.auto_tags,
                    "repo_count": f.repo_count,
                    "parent_id": f.parent_id,
                    "path": paths[f.id],
                }
                for f in folders
            ],
            "cache": await _cache_info(cache, "cache"),
        }

    elif name == "create_virtual_folder":
        name_arg = arguments["name"]
        auto_tags = arguments.get("auto_tags", [])
        description = arguments.get("description", "")

        folder = await folder_mgr.create_folder(name_arg, auto_tags, description)
        return {
            "success": True,
            "folder": {"id": folder.id, "name": folder.name, "auto_tags": folder.auto_tags},
        }

    elif name == "delete_virtual_folder":
        folder_id = arguments["folder_id"]
        await folder_mgr.delete_folder(folder_id)
        return {"success": True, "message": f"Deleted folder {folder_id}"}

    elif name == "get_folder_repos":
        folder_id = arguments["folder_id"]
        repos = await folder_mgr.get_folder_repos(folder_id)
        return {
            "count": len(repos),
            "repos": [{"id": r.id, "full_name": r.full_name, "stars": r.stars_count} for r in repos],
            "cache": await _cache_info(cache, "cache"),
        }

    # Repo-folder operations
    elif name == "add_repo_to_folder":
        repo_id = arguments["repo_id"]
        folder_id = arguments["folder_id"]
        await folder_mgr.add_repo_to_folder(repo_id, folder_id)
        return {"success": True, "message": "Repo added to folder"}

    elif name == "remove_repo_from_folder":
        repo_id = arguments["repo_id"]
        folder_id = arguments["folder_id"]
        await folder_mgr.remove_repo_from_folder(repo_id, folder_id)
        return {"success": True, "message": "Repo removed from folder"}

    elif name == "move_repo_to_folder":
        repo_id = arguments["repo_id"]
        from_folder_id = arguments["from_folder_id"]
        to_folder_id = arguments["to_folder_id"]
        await folder_mgr.move_repo(repo_id, from_folder_id, to_folder_id)
        return {"success": True, "message": "Repo moved"}

    # Auto-categorization
    elif name == "auto_categorize_all":
        stats = await folder_mgr.auto_categorize_all()
        return {"success": True, "stats": stats}

    elif name == "suggest_folders_for_repo":
        repo_id = arguments["repo_id"]
        repo = await cache.get_repo(repo_id)
        if not repo:
            return {"error": "Repo not found"}

        suggestions = await folder_mgr.suggest_folders_for_repo(repo)
        return {
            "count": len(suggestions),
            "folders": [{"id": f.id, "name": f.name} for f in suggestions],
        }

    # Statistics
    elif name == "get_folder_stats":
        folder_id = arguments["folder_id"]
        stats = await folder_mgr.get_folder_stats(folder_id)
        stats["cache"] = await _cache_info(cache, "cache")
        return stats

    elif name == "get_cache_stats":
        stats = await cache.get_stats()
        stats["cache"] = await _cache_info(cache, "cache")
        return stats

    else:
        return {"error": f"Unknown tool: {name}"}
