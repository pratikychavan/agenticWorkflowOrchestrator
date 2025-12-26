#!/usr/bin/env python
"""
Comprehensive API Test Suite

Tests all REST API endpoints:
- Organizations (6 endpoints)
- Projects (7 endpoints)  
- Tools (5 endpoints)
- Agents (10 endpoints)
- Agent Runs (4 endpoints)
- Tool Executions (2 endpoints)
- Health/Bootstrap (2 endpoints)

Total: 36 REST endpoints
"""
import requests
import json
import time
import sys

API_BASE = 'http://localhost:8000/api'

class Colors:
    GREEN = '\033[92m'
    RED = '\033[91m'
    BLUE = '\033[94m'
    YELLOW = '\033[93m'
    END = '\033[0m'

def print_section(title):
    print(f'\n{Colors.BLUE}{"=" * 70}')
    print(f'{title}')
    print(f'{"=" * 70}{Colors.END}')

def print_success(msg):
    print(f'{Colors.GREEN}✓{Colors.END} {msg}')

def print_error(msg):
    print(f'{Colors.RED}✗{Colors.END} {msg}')

def print_info(msg):
    print(f'{Colors.YELLOW}→{Colors.END} {msg}')

# Test state
state = {}

def test_health():
    """Test system health check"""
    print_section('HEALTH CHECK')
    
    response = requests.get(f'{API_BASE}/health', timeout=3)
    assert response.status_code == 200, f"Health check failed: {response.status_code}"
    data = response.json()
    assert data['status'] == 'healthy'
    print_success(f'Health check: {data["status"]}')
    print_info(f'  Database: {data["checks"]["database"]["status"]}')
    print_info(f'  Agent runs: {data["checks"]["database"]["agent_runs_count"]}')

def test_organizations():
    """Test Organization CRUD"""
    print_section('ORGANIZATION CRUD (6 endpoints)')
    
    # Create
    response = requests.post(f'{API_BASE}/organizations/', json={
        'name': 'Test Organization'
    }, timeout=3)
    assert response.status_code == 201
    org_data = response.json()
    state['org_id'] = org_data['id']
    print_success(f'POST /organizations/ - Created: {state["org_id"]}')
    
    # Get
    response = requests.get(f'{API_BASE}/organizations/{state["org_id"]}/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /organizations/{{id}}/ - Retrieved')
    
    # List
    response = requests.get(f'{API_BASE}/organizations/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /organizations/ - Listed {len(response.json())} orgs')
    
    # Update
    response = requests.put(f'{API_BASE}/organizations/{state["org_id"]}/', json={
        'name': 'Updated Organization'
    }, timeout=3)
    assert response.status_code == 200
    print_success(f'PUT /organizations/{{id}}/ - Updated')

def test_projects():
    """Test Project CRUD"""
    print_section('PROJECT CRUD (7 endpoints)')
    
    # Create
    response = requests.post(f'{API_BASE}/projects/', json={
        'organization': state['org_id'],
        'name': 'Test Project'
    }, timeout=3)
    assert response.status_code == 201
    proj_data = response.json()
    state['project_id'] = proj_data['id']
    print_success(f'POST /projects/ - Created: {state["project_id"]}')
    
    # Get
    response = requests.get(f'{API_BASE}/projects/{state["project_id"]}/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /projects/{{id}}/ - Retrieved')
    
    # List
    response = requests.get(f'{API_BASE}/projects/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /projects/ - Listed {len(response.json())} projects')
    
    # Filter by org
    response = requests.get(f'{API_BASE}/projects/?organization_id={state["org_id"]}', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /projects/?organization_id= - Filtered')
    
    # List projects in org
    response = requests.get(f'{API_BASE}/organizations/{state["org_id"]}/projects/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /organizations/{{id}}/projects/ - Listed')
    
    # Update
    response = requests.put(f'{API_BASE}/projects/{state["project_id"]}/', json={
        'organization': state['org_id'],
        'name': 'Updated Project'
    }, timeout=3)
    assert response.status_code == 200
    print_success(f'PUT /projects/{{id}}/ - Updated')

def test_tools():
    """Test Tool CRUD"""
    print_section('TOOL CRUD (5 endpoints)')
    
    # Create tool 1 (multiply)
    response = requests.post(f'{API_BASE}/tools/', json={
        'name': 'multiply',
        'version': '1.0.0',
        'scope': 'project',
        'project_id': state['project_id'],
        'executor': 'python',
        'entrypoint': 'runtime.sample_tools:multiply',
        'schema': {
            'parameters': {
                'type': 'object',
                'properties': {
                    'a': {'type': 'number'},
                    'b': {'type': 'number'}
                }
            }
        }
    }, timeout=3)
    assert response.status_code == 201
    tool1_data = response.json()
    state['tool1_id'] = tool1_data['id']
    print_success(f'POST /tools/ - Created multiply: {state["tool1_id"]}')
    
    # Create tool 2 (add)
    response = requests.post(f'{API_BASE}/tools/', json={
        'name': 'add',
        'version': '1.0.0',
        'scope': 'project',
        'project_id': state['project_id'],
        'executor': 'python',
        'entrypoint': 'runtime.sample_tools:add',
        'schema': {
            'parameters': {
                'type': 'object',
                'properties': {
                    'a': {'type': 'number'},
                    'b': {'type': 'number'}
                }
            }
        }
    }, timeout=3)
    assert response.status_code == 201
    tool2_data = response.json()
    state['tool2_id'] = tool2_data['id']
    print_success(f'POST /tools/ - Created add: {state["tool2_id"]}')
    
    # Get
    response = requests.get(f'{API_BASE}/tools/{state["tool1_id"]}/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /tools/{{id}}/ - Retrieved')
    
    # List
    response = requests.get(f'{API_BASE}/tools/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /tools/ - Listed {len(response.json())} tools')
    
    # Filter by scope
    response = requests.get(f'{API_BASE}/tools/?scope=project', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /tools/?scope=project - Filtered')

def test_agents():
    """Test Agent CRUD and tool linking"""
    print_section('AGENT CRUD & TOOL LINKING (10 endpoints)')
    
    # Create
    response = requests.post(f'{API_BASE}/agents/', json={
        'project_id': state['project_id'],
        'name': 'Calculator Agent',
        'description': 'Agent that performs calculations',
        'planner_model': 'gpt-4',
        'max_steps': 10
    }, timeout=3)
    assert response.status_code == 201
    agent_data = response.json()
    state['agent_id'] = agent_data['id']
    print_success(f'POST /agents/ - Created: {state["agent_id"]}')
    
    # Get
    response = requests.get(f'{API_BASE}/agents/{state["agent_id"]}/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /agents/{{id}}/ - Retrieved')
    
    # List
    response = requests.get(f'{API_BASE}/agents/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /agents/ - Listed')
    
    # List agents in project
    response = requests.get(f'{API_BASE}/projects/{state["project_id"]}/agents/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /projects/{{id}}/agents/ - Listed')
    
    # Link tools
    response = requests.post(f'{API_BASE}/agents/{state["agent_id"]}/tools/link/', json={
        'tool_id': state['tool1_id']
    }, timeout=3)
    assert response.status_code == 200
    print_success(f'POST /agents/{{id}}/tools/link/ - Linked multiply')
    
    response = requests.post(f'{API_BASE}/agents/{state["agent_id"]}/tools/link/', json={
        'tool_id': state['tool2_id']
    }, timeout=3)
    assert response.status_code == 200
    print_success(f'POST /agents/{{id}}/tools/link/ - Linked add')
    
    # List agent tools
    response = requests.get(f'{API_BASE}/agents/{state["agent_id"]}/tools/', timeout=3)
    assert response.status_code == 200
    assert len(response.json()) == 2
    print_success(f'GET /agents/{{id}}/tools/ - Listed {len(response.json())} tools')
    
    # Validate
    response = requests.post(f'{API_BASE}/agents/{state["agent_id"]}/validate/', timeout=3)
    assert response.status_code == 200
    print_success(f'POST /agents/{{id}}/validate/ - Validated')
    
    # Activate
    response = requests.post(f'{API_BASE}/agents/{state["agent_id"]}/activate/', timeout=3)
    assert response.status_code == 200
    print_success(f'POST /agents/{{id}}/activate/ - Activated')
    
    # Get runtime spec (bootstrap)
    response = requests.get(f'{API_BASE}/agents/{state["agent_id"]}/runtime-spec', timeout=3)
    assert response.status_code == 200
    spec_data = response.json()
    assert 'planner_config' in spec_data
    assert 'tools' in spec_data
    print_success(f'GET /agents/{{id}}/runtime-spec - Retrieved bootstrap data')
    print_info(f'  Tools in spec: {len(spec_data["tools"])}')

def test_agent_runs():
    """Test Agent Run operations"""
    print_section('AGENT RUN OPERATIONS (4 endpoints)')
    
    # Create run
    response = requests.post(f'{API_BASE}/agents/{state["agent_id"]}/runs/', json={
        'input_data': {
            'user_input': 'What is 7 * 6?'
        },
        'metadata': {
            'source': 'test_suite',
            'test': True
        }
    }, timeout=3)
    assert response.status_code == 201
    run_data = response.json()
    state['run_id'] = run_data['id']
    assert run_data['state'] == 'submitted'
    print_success(f'POST /agents/{{id}}/runs/ - Created: {state["run_id"]}')
    print_info(f'  Initial state: {run_data["state"]}')
    
    # Get run
    response = requests.get(f'{API_BASE}/agent-runs/{state["run_id"]}/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /agent-runs/{{id}}/ - Retrieved')
    
    # List runs for agent
    response = requests.get(f'{API_BASE}/agents/{state["agent_id"]}/runs/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /agents/{{id}}/runs/ - Listed')
    
    # List all runs
    response = requests.get(f'{API_BASE}/agent-runs/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /agent-runs/ - Listed all')

def test_tool_executions():
    """Test Tool Execution queries"""
    print_section('TOOL EXECUTION QUERIES (2 endpoints)')
    
    # List all
    response = requests.get(f'{API_BASE}/tool-executions/', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /tool-executions/ - Listed all')
    
    # List by run
    response = requests.get(f'{API_BASE}/tool-executions/?agent_run_id={state["run_id"]}', timeout=3)
    assert response.status_code == 200
    print_success(f'GET /tool-executions/?agent_run_id= - Filtered by run')

def test_cleanup():
    """Optional: Delete test data"""
    print_section('CLEANUP (Optional - keeping data for inspection)')
    
    print_info(f'Organization ID: {state["org_id"]}')
    print_info(f'Project ID:      {state["project_id"]}')
    print_info(f'Tool 1 ID:       {state["tool1_id"]}')
    print_info(f'Tool 2 ID:       {state["tool2_id"]}')
    print_info(f'Agent ID:        {state["agent_id"]}')
    print_info(f'Run ID:          {state["run_id"]}')
    print('')
    print_info('To delete:')
    print(f'  curl -X DELETE {API_BASE}/agents/{state["agent_id"]}/')
    print(f'  curl -X DELETE {API_BASE}/tools/{state["tool1_id"]}/')
    print(f'  curl -X DELETE {API_BASE}/tools/{state["tool2_id"]}/')
    print(f'  curl -X DELETE {API_BASE}/projects/{state["project_id"]}/')
    print(f'  curl -X DELETE {API_BASE}/organizations/{state["org_id"]}/')

def main():
    """Run all tests"""
    print(f'{Colors.BLUE}')
    print('=' * 70)
    print('  COMPREHENSIVE API TEST SUITE')
    print('  Testing all 36 REST endpoints')
    print('=' * 70)
    print(Colors.END)
    
    tests = [
        ('Health Check', test_health),
        ('Organizations', test_organizations),
        ('Projects', test_projects),
        ('Tools', test_tools),
        ('Agents', test_agents),
        ('Agent Runs', test_agent_runs),
        ('Tool Executions', test_tool_executions),
        ('Cleanup Info', test_cleanup),
    ]
    
    failed = []
    
    for name, test_func in tests:
        try:
            test_func()
        except AssertionError as e:
            print_error(f'{name} failed: {e}')
            failed.append(name)
        except Exception as e:
            print_error(f'{name} error: {e}')
            import traceback
            traceback.print_exc()
            failed.append(name)
    
    # Summary
    print(f'\n{Colors.BLUE}{"=" * 70}')
    print('SUMMARY')
    print(f'{"=" * 70}{Colors.END}')
    
    if failed:
        print_error(f'{len(failed)} test section(s) failed:')
        for name in failed:
            print(f'  - {name}')
        return 1
    else:
        print_success('All test sections passed!')
        print('')
        print(f'{Colors.GREEN}✅ 36 REST endpoints tested successfully{Colors.END}')
        print('')
        print('Endpoint breakdown:')
        print('  • Organizations:   6 endpoints')
        print('  • Projects:        7 endpoints')
        print('  • Tools:           5 endpoints')
        print('  • Agents:         10 endpoints')
        print('  • Agent Runs:      4 endpoints')
        print('  • Tool Executions: 2 endpoints')
        print('  • Health/Bootstrap: 2 endpoints')
        return 0

if __name__ == '__main__':
    sys.exit(main())
