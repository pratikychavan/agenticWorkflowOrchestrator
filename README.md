# Agent Execution Platform

Enterprise-grade LLM agent orchestration platform with REST API control plane, asynchronous execution, and comprehensive observability.

## Overview

A production-ready platform for orchestrating LLM agents with tool execution capabilities. Built with Django + PostgreSQL + Django REST Framework.

### Architecture

```
┌─────────────────────────────────────────────┐
│      CONTROL PLANE (REST APIs)              │
│  - Manage organizations/projects            │
│  - Create/configure agents & tools          │
│  - Trigger runs (async)                     │
│  - Query state & results                    │
└─────────────────────────────────────────────┘
                    ↓
┌─────────────────────────────────────────────┐
│       DATA PLANE (Agent Runners)            │
│  - Poll for submitted runs                  │
│  - Fetch immutable runtime spec             │
│  - Execute agent loop with LLM              │
│  - Submit tool executions                   │
│  - Update state in database                 │
└─────────────────────────────────────────────┘
                    ↓
┌─────────────────────────────────────────────┐
│     EXECUTION PLANE (Tool Executors)        │
│  - Python in-process                        │
│  - Docker containers                        │
│  - Remote HTTP APIs                         │
└─────────────────────────────────────────────┘
```

**Key Principles:**
- Database is single source of truth
- APIs only trigger/query, never execute
- Agent runners execute asynchronously
- Immutable specs ensure determinism
- Full state transition audit trail

## Quick Start

### 1. Installation

```bash
# Install dependencies
pip install django==6.0 psycopg2-binary djangorestframework openai

# Setup database
python manage.py migrate

# Start server
python manage.py runserver
```

### 2. Test APIs

```bash
# Run comprehensive test suite (36 endpoints)
python scripts/test_all_apis.py

# Or test manually
curl http://localhost:8000/api/health
```

### 3. Import Postman Collection

Import `postman_collection.json` into Postman for interactive API testing.

## REST API (36 Endpoints)

### Organizations (6)
- `POST /api/organizations/` - Create
- `GET /api/organizations/` - List
- `GET /api/organizations/{id}/` - Get
- `PUT /api/organizations/{id}/` - Update
- `DELETE /api/organizations/{id}/` - Delete
- `GET /api/organizations/{id}/projects/` - List projects

### Projects (7)
- `POST /api/projects/` - Create
- `GET /api/projects/` - List (filter: organization_id)
- `GET /api/projects/{id}/` - Get
- `PUT /api/projects/{id}/` - Update
- `DELETE /api/projects/{id}/` - Delete
- `GET /api/projects/{id}/agents/` - List agents

### Tools (5)
- `POST /api/tools/` - Create
- `GET /api/tools/` - List (filter: scope)
- `GET /api/tools/{id}/` - Get
- `PUT /api/tools/{id}/` - Update
- `DELETE /api/tools/{id}/` - Delete

### Agents (10)
- `POST /api/agents/` - Create
- `GET /api/agents/` - List
- `GET /api/agents/{id}/` - Get
- `PUT /api/agents/{id}/` - Update (inactive only)
- `DELETE /api/agents/{id}/` - Delete
- `POST /api/agents/{id}/validate/` - Validate
- `POST /api/agents/{id}/activate/` - Activate
- `POST /api/agents/{id}/deactivate/` - Deactivate
- `GET /api/agents/{id}/tools/` - List tools
- `POST /api/agents/{id}/tools/link/` - Link tool
- `POST /api/agents/{id}/tools/unlink/` - Unlink tool

### Agent Runs (4)
- `POST /api/agents/{id}/runs/` - Trigger (async)
- `GET /api/agents/{id}/runs/` - List
- `GET /api/agent-runs/{id}/` - Get
- `POST /api/agent-runs/{id}/cancel/` - Cancel

### Tool Executions (2)
- `GET /api/tool-executions/` - List (filter: agent_run_id)
- `GET /api/tool-executions/{id}/` - Get

### System (2)
- `GET /api/health` - Health check
- `GET /api/agents/{id}/runtime-spec` - Bootstrap

## Example Usage

```bash
# 1. Create org & project
ORG=$(curl -s -X POST http://localhost:8000/api/organizations/ \
  -H "Content-Type: application/json" \
  -d '{"name": "Acme"}' | jq -r '.id')

PROJECT=$(curl -s -X POST http://localhost:8000/api/projects/ \
  -H "Content-Type: application/json" \
  -d "{\"organization\": \"$ORG\", \"name\": \"AI\"}" | jq -r '.id')

# 2. Create tool
TOOL=$(curl -s -X POST http://localhost:8000/api/tools/ \
  -H "Content-Type: application/json" \
  -d "{\"name\": \"multiply\", \"version\": \"1.0\", \"scope\": \"project\", 
       \"project_id\": \"$PROJECT\", \"executor\": \"python\",
       \"entrypoint\": \"runtime.sample_tools:multiply\",
       \"schema\": {}}" | jq -r '.id')

# 3. Create & configure agent
AGENT=$(curl -s -X POST http://localhost:8000/api/agents/ \
  -H "Content-Type: application/json" \
  -d "{\"project_id\": \"$PROJECT\", \"name\": \"Calculator\",
       \"planner_model\": \"gpt-4\", \"max_steps\": 10}" | jq -r '.id')

curl -X POST http://localhost:8000/api/agents/$AGENT/tools/link/ \
  -H "Content-Type: application/json" -d "{\"tool_id\": \"$TOOL\"}"

curl -X POST http://localhost:8000/api/agents/$AGENT/activate/

# 4. Trigger run
RUN=$(curl -s -X POST http://localhost:8000/api/agents/$AGENT/runs/ \
  -H "Content-Type: application/json" \
  -d '{"input_data": {"user_input": "What is 7 * 6?"}}' | jq -r '.id')

# 5. Execute (separate process)
python -m runtime.agent_runner --agent-run-id $RUN --mock

# 6. Query result
curl http://localhost:8000/api/agent-runs/$RUN/ | jq '.result'
```

## Key Features

### Immutability
- Agents activated with materialized spec
- Cannot modify active agents
- Ensures deterministic execution

### State Machine
```
submitted → running → completed/failed/cancelled
```
- Full audit trail in StateTransition
- Stuck execution detection

### Security
- Tool entrypoints hidden from API
- Org/project isolation ready
- Input validation throughout

### Observability
- State transition history
- Tool execution tracking
- Health checks
- Structured logging

## Project Structure

```
├── api/                    # REST API layer
├── agents/                 # Agent management
├── executions/             # Run tracking
├── organizations/          # Org hierarchy
├── projects/               # Project hierarchy
├── tools/                  # Tool definitions
├── runtime/                # Execution engines
├── scripts/
│   └── test_all_apis.py   # Comprehensive tests
└── postman_collection.json
```

## Testing

```bash
# Run all 36 endpoint tests
python scripts/test_all_apis.py

# Expected output:
# ✅ 36 REST endpoints tested successfully

# Demo with mock LLM
python scripts/demo_agent_run.py --mock
```

## Production Deployment

### Requirements
- Python 3.10+
- PostgreSQL 13+
- Redis (for Celery)
- WSGI server (gunicorn)

### Checklist
- [ ] Enable authentication
- [ ] Configure production DB
- [ ] Set up Redis
- [ ] Deploy agent runners separately
- [ ] Configure monitoring
- [ ] Enable rate limiting
- [ ] Set up backups

### Scaling
- **Control Plane**: Django with load balancer
- **Data Plane**: Horizontal runner scaling
- **Database**: PostgreSQL replication
- **Execution**: Separate tool executors

## Architecture Decisions

**Why Async?** - Enables long-running agents, cancellation, horizontal scaling

**Why Immutable Specs?** - Guarantees reproducibility, prevents race conditions

**Why Database as Truth?** - Single consistency point, transaction safety, audit trail

**Why Separate Planes?** - Clean boundaries, independent scaling, prevents coupling

## License

[Your license]

## Contributing

[Contribution guidelines]
