import os
import requests
from mcp.server.fastmcp import FastMCP
import asyncio
from typing import List, Dict, Any

# ------------------------
# Load required environment variables (fail fast if missing)
# ------------------------
JIRA_URL = os.environ.get("JIRA_URL", "https://paymentsconfluence.atlassian.net")
JIRA_EMAIL = os.environ.get("JIRA_EMAIL")
JIRA_API_TOKEN = os.environ.get("JIRA_API_TOKEN")

CONFLUENCE_URL = os.environ.get("CONFLUENCE_URL", "https://paymentsconfluence.atlassian.net/wiki")
CONFLUENCE_EMAIL = os.environ.get("CONFLUENCE_EMAIL")
CONFLUENCE_API_TOKEN = os.environ.get("CONFLUENCE_API_TOKEN")

# Check required variables and raise errors if not set
if not JIRA_EMAIL or not JIRA_API_TOKEN:
    raise EnvironmentError("JIRA_EMAIL and JIRA_API_TOKEN must be set in environment variables.")

if not CONFLUENCE_EMAIL or not CONFLUENCE_API_TOKEN:
    raise EnvironmentError("CONFLUENCE_EMAIL and CONFLUENCE_API_TOKEN must be set in environment variables.")

# ------------------------
# Create MCP server instance
# ------------------------
mcp = FastMCP(
    "agile_jira_confluence_mcp",
    host="0.0.0.0",   # 👈 allow external HTTP access
    port=8088,
    stateless_http="true",
    log_level="INFO"
)

jira_headers = {"Accept": "application/json"}
jira_auth = (JIRA_EMAIL, JIRA_API_TOKEN)

confluence_headers = {"Accept": "application/json"}
confluence_auth = (CONFLUENCE_EMAIL, CONFLUENCE_API_TOKEN)


# ------------------------
# Helper function for safe API calls
# ------------------------
def safe_get(url, headers, auth, params=None):
    try:
        response = requests.get(url, headers=headers, auth=auth, params=params)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        print(f"[ERROR] GET request to {url} failed: {e}")
        return {"error": str(e)}

def safe_post(url, headers, auth, json_payload):
    try:
        response = requests.post(url, headers=headers, auth=auth, json=json_payload)
        if response.status_code not in [200, 201]:
            print(f"[ERROR] POST {url} failed: {response.status_code} - {response.text}")
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        print(f"[ERROR] POST request to {url} failed: {e}")
        return {"error": str(e)}

def safe_put(url, headers, auth, json_payload):
    try:
        response = requests.put(url, headers=headers, auth=auth, json=json_payload)
        if response.status_code not in [200, 204]:
            print(f"[ERROR] PUT {url} failed: {response.status_code} - {response.text}")
        response.raise_for_status()
        return response.json() if response.text else {"success": True}
    except requests.exceptions.RequestException as e:
        print(f"[ERROR] PUT request to {url} failed: {e}")
        return {"error": str(e)}
    
@mcp.tool()
def create_transcript_task(project_key: str, summary: str, description: str, task_category: str = "general"):
    """Create a task from meeting transcript analysis - simple wrapper around create_issue
    
    Args:
        project_key: The project key (e.g., 'TEST')
        summary: Task title/summary
        description: Task description
        task_category: Category of task (action/decision/followup/general)
    """
    
    # Create simple ADF formatted description
    adf_description = {
        "type": "doc",
        "version": 1,
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {
                        "type": "text",
                        "text": description
                    }
                ]
            }
        ]
    }
    
    # Add category prefix to summary for easy identification
    category_prefixes = {
        "action": "Action: ",
        "decision": "Decision: ", 
        "followup": "Follow-up: ",
        "general": ""
    }
    
    final_summary = category_prefixes.get(task_category, "") + summary
    
    # Use existing create_issue logic
    url = f"{JIRA_URL}/rest/api/3/issue"
    
    payload = {
        "fields": {
            "project": {"key": project_key},
            "summary": final_summary,
            "description": adf_description,
            "issuetype": {"name": "Task"}
        }
    }
    
    print(f"[DEBUG] Creating transcript task: {final_summary}")
    return safe_post(
        url,
        headers={**jira_headers, "Content-Type": "application/json"},
        auth=jira_auth,
        json_payload=payload
    )

@mcp.tool()
def create_bulk_transcript_tasks(project_key: str, tasks: List[Dict[str, str]]):
    """Create multiple tasks from meeting transcript at once
    
    Args:
        project_key: The project key (e.g., 'TEST')
        tasks: List of task dictionaries with keys: summary, description, task_category
               Example: [{"summary": "Research APIs", "description": "Look into options", "task_category": "action"}]
    """
    
    results = []
    
    for task_data in tasks:
        try:
            result = create_transcript_task(
                project_key=project_key,
                summary=task_data.get('summary', 'Untitled Task'),
                description=task_data.get('description', 'No description provided'),
                task_category=task_data.get('task_category', 'general')
            )
            
            results.append({
                "summary": task_data.get('summary'),
                "category": task_data.get('task_category'),
                "result": result,
                "status": "success" if "key" in result else "failed"
            })
            
        except Exception as e:
            results.append({
                "summary": task_data.get('summary', 'Unknown'),
                "category": task_data.get('task_category', 'unknown'),
                "result": {"error": str(e)},
                "status": "failed"
            })
    
    return {
        "total_tasks": len(tasks),
        "successful": len([r for r in results if r["status"] == "success"]),
        "failed": len([r for r in results if r["status"] == "failed"]),
        "tasks": results
    }


@mcp.tool()
def get_project_info(project_key: str):
    """Get project information including available issue types and custom fields"""
    url = f"{JIRA_URL}/rest/api/3/project/{project_key}"
    print(f"[DEBUG] GET project info: {url}")
    return safe_get(url, jira_headers, jira_auth)


@mcp.tool()
def get_issue_fields():
    """Get all available fields in Jira (useful for finding custom field IDs)"""
    url = f"{JIRA_URL}/rest/api/3/field"
    print(f"[DEBUG] GET available fields: {url}")
    return safe_get(url, jira_headers, jira_auth)

@mcp.tool()
def get_issue(issue_key: str):
    """Fetch a Jira issue by key"""
    url = f"{JIRA_URL}/rest/api/3/issue/{issue_key}"
    print(f"[DEBUG] GET {url}")
    return safe_get(url, jira_headers, jira_auth)


@mcp.tool()
def search_issues(jql: str, max_results: int = 5):
    """Search Jira issues using JQL"""
    url = f"{JIRA_URL}/rest/api/3/search"
    params = {"jql": jql, "maxResults": max_results}
    print(f"[DEBUG] GET {url} with {params}")
    return safe_get(url, jira_headers, jira_auth, params=params)


@mcp.tool()
def create_issue(project_key: str, summary: str, description: dict, issue_type: str = "Task"):
    """Create a new Jira issue (with ADF description support)"""
    url = f"{JIRA_URL}/rest/api/3/issue"

    payload = {
        "fields": {
            "project": {"key": project_key},
            "summary": summary,
            "description": description,   # 👈 send dict directly
            "issuetype": {"name": issue_type}
        }
    }

    print(f"[DEBUG] POST {url} with {payload}")
    return safe_post(
        url,
        headers={**jira_headers, "Content-Type": "application/json"},
        auth=jira_auth,
        json_payload=payload
    )


@mcp.tool()
def create_page(space_key: str, title: str, content: str, parent_id: str = None):
    """Create a new Confluence page"""
    url = f"{CONFLUENCE_URL}/rest/api/content"
    
    payload = {
        "type": "page",
        "title": title,
        "space": {"key": space_key},
        "body": {
            "storage": {
                "value": content,
                "representation": "storage"
            }
        }
    }
    
    if parent_id:
        payload["ancestors"] = [{"id": parent_id}]
    
    print(f"[DEBUG] POST {url}")
    return safe_post(
        url,
        headers={**confluence_headers, "Content-Type": "application/json"},
        auth=confluence_auth,
        json_payload=payload
    )


@mcp.tool()
def get_page(page_id: str, expand: str = "body.storage,version"):
    """Fetch a Confluence page by ID"""
    url = f"{CONFLUENCE_URL}/rest/api/content/{page_id}"
    params = {"expand": expand}
    print(f"[DEBUG] GET {url} with params: {params}")
    return safe_get(url, confluence_headers, confluence_auth, params=params)


@mcp.tool()
def search_pages(cql: str, max_results: int = 5):
    """Search Confluence pages using CQL"""
    url = f"{CONFLUENCE_URL}/rest/api/content/search"
    params = {"cql": cql, "limit": max_results}
    print(f"[DEBUG] GET {url} with params: {params}")
    return safe_get(url, confluence_headers, confluence_auth, params=params)


@mcp.tool()
def health():
    return {"status": "ok"}


@mcp.tool()
def greet(name: str) -> str:
    return f"Hello, {name}!"


# ------------------------
# Start MCP server on HTTP
# ------------------------
async def main():
    print("🚀 Starting Enhanced Agile Jira + Confluence MCP server on HTTP (port 8088)...")
    await mcp.run_streamable_http_async()


if __name__ == "__main__":
    asyncio.run(main())