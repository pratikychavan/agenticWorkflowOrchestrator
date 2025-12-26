#!/bin/bash
#
# Complete API Flow with Organization and Project CRUD
# =====================================================
# This script demonstrates the COMPLETE lifecycle including:
# 0. Create Organization
# 1. Create Project
# 2. Create Agent
# 3. Link Tools
# 4. Validate & Activate
# 5. Trigger Execution
# 6. Query Results
#

set -e  # Exit on error

API_BASE="http://localhost:8000/api"

echo "=========================================="
echo "Complete Agent Platform API Flow"
echo "=========================================="
echo ""

# ==========================================
# STEP 0: Create Organization
# ==========================================
echo "STEP 0: Create Organization"
RESPONSE=$(curl -s -X POST "${API_BASE}/organizations/" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Acme Corporation"
  }')

ORGANIZATION_ID=$(echo "$RESPONSE" | jq -r '.id')
echo "✓ Created Organization: $ORGANIZATION_ID"
echo "  Response: $RESPONSE" | jq '.'
echo ""

# ==========================================
# STEP 1: Create Project
# ==========================================
echo "STEP 1: Create Project"
RESPONSE=$(curl -s -X POST "${API_BASE}/projects/" \
  -H "Content-Type: application/json" \
  -d "{
    \"organization\": \"$ORGANIZATION_ID\",
    \"name\": \"AI Automation Project\"
  }")

PROJECT_ID=$(echo "$RESPONSE" | jq -r '.id')
echo "✓ Created Project: $PROJECT_ID"
echo "  Response: $RESPONSE" | jq '.'
echo ""

# ==========================================
# STEP 2: List Projects in Organization
# ==========================================
echo "STEP 2: List Projects in Organization"
curl -s -X GET "${API_BASE}/organizations/${ORGANIZATION_ID}/projects/" | jq '.'
echo ""

# ==========================================
# STEP 3: Create Agent
# ==========================================
echo "STEP 3: Create Agent"
RESPONSE=$(curl -s -X POST "${API_BASE}/agents/" \
  -H "Content-Type: application/json" \
  -d "{
    \"project_id\": \"$PROJECT_ID\",
    \"name\": \"Calculator Agent\",
    \"description\": \"An agent that performs arithmetic operations\",
    \"planner_model\": \"gpt-4\",
    \"max_steps\": 10
  }")

AGENT_ID=$(echo "$RESPONSE" | jq -r '.id')
echo "✓ Created Agent: $AGENT_ID"
echo "  Response: $RESPONSE" | jq '.'
echo ""

# ==========================================
# STEP 4: List Agents in Project
# ==========================================
echo "STEP 4: List Agents in Project"
curl -s -X GET "${API_BASE}/projects/${PROJECT_ID}/agents/" | jq '.'
echo ""

# ==========================================
# STEP 5: Get Tool IDs (for linking)
# ==========================================
echo "STEP 5: Get Available Tools"
echo "Note: Tools must be created via Django admin or migrations"
echo "Looking for 'multiply' and 'add' tools..."
echo ""

# Get tool IDs from database (this assumes tools exist)
MULTIPLY_TOOL_ID=$(python manage.py shell -c "
from tools.models import Tool
tool = Tool.objects.filter(name='multiply').first()
print(tool.id if tool else 'NOT_FOUND')
" 2>/dev/null || echo "NOT_FOUND")

ADD_TOOL_ID=$(python manage.py shell -c "
from tools.models import Tool
tool = Tool.objects.filter(name='add').first()
print(tool.id if tool else 'NOT_FOUND')
" 2>/dev/null || echo "NOT_FOUND")

if [ "$MULTIPLY_TOOL_ID" = "NOT_FOUND" ] || [ "$ADD_TOOL_ID" = "NOT_FOUND" ]; then
  echo "⚠️  Tools not found. Creating them now..."
  
  # Create multiply tool
  python manage.py shell -c "
from tools.models import Tool
Tool.objects.get_or_create(
    name='multiply',
    defaults={
        'description': 'Multiply two numbers',
        'entrypoint': 'runtime.sample_tools:multiply'
    }
)
"
  
  # Create add tool
  python manage.py shell -c "
from tools.models import Tool
Tool.objects.get_or_create(
    name='add',
    defaults={
        'description': 'Add two numbers',
        'entrypoint': 'runtime.sample_tools:add'
    }
)
"
  
  echo "✓ Tools created"
  
  # Re-fetch IDs
  MULTIPLY_TOOL_ID=$(python manage.py shell -c "
from tools.models import Tool
print(Tool.objects.get(name='multiply').id)
")
  
  ADD_TOOL_ID=$(python manage.py shell -c "
from tools.models import Tool
print(Tool.objects.get(name='add').id)
")
fi

echo "✓ Multiply Tool: $MULTIPLY_TOOL_ID"
echo "✓ Add Tool: $ADD_TOOL_ID"
echo ""

# ==========================================
# STEP 6: Link Tools to Agent
# ==========================================
echo "STEP 6: Link Tools to Agent"
python manage.py shell -c "
from agents.models import Agent, AgentTool
from tools.models import Tool
agent = Agent.objects.get(id='$AGENT_ID')
multiply_tool = Tool.objects.get(id='$MULTIPLY_TOOL_ID')
add_tool = Tool.objects.get(id='$ADD_TOOL_ID')
AgentTool.objects.get_or_create(agent=agent, tool=multiply_tool)
AgentTool.objects.get_or_create(agent=agent, tool=add_tool)
print('✓ Tools linked')
"
echo ""

# ==========================================
# STEP 7: Validate Agent
# ==========================================
echo "STEP 7: Validate Agent"
RESPONSE=$(curl -s -X POST "${API_BASE}/agents/${AGENT_ID}/validate/")
echo "$RESPONSE" | jq '.'
echo ""

# ==========================================
# STEP 8: Activate Agent
# ==========================================
echo "STEP 8: Activate Agent"
RESPONSE=$(curl -s -X POST "${API_BASE}/agents/${AGENT_ID}/activate/")
echo "$RESPONSE" | jq '.'
echo ""

# ==========================================
# STEP 9: Get Runtime Spec
# ==========================================
echo "STEP 9: Get Runtime Spec (Bootstrap Data)"
curl -s -X GET "${API_BASE}/agents/${AGENT_ID}/runtime-spec" | jq '.'
echo ""

# ==========================================
# STEP 10: Trigger Agent Run
# ==========================================
echo "STEP 10: Trigger Agent Run"
RESPONSE=$(curl -s -X POST "${API_BASE}/agents/${AGENT_ID}/runs/" \
  -H "Content-Type: application/json" \
  -d '{
    "input_data": {
      "user_input": "What is 7 * 6?"
    },
    "metadata": {
      "source": "api_test",
      "test": true
    }
  }')

AGENT_RUN_ID=$(echo "$RESPONSE" | jq -r '.id')
echo "✓ Triggered Run: $AGENT_RUN_ID"
echo "  Response: $RESPONSE" | jq '.'
echo ""

# ==========================================
# STEP 11: Poll Run Status
# ==========================================
echo "STEP 11: Poll Run Status"
echo "Waiting for run to complete..."

MAX_ATTEMPTS=30
ATTEMPT=0
while [ $ATTEMPT -lt $MAX_ATTEMPTS ]; do
  RESPONSE=$(curl -s -X GET "${API_BASE}/agent-runs/${AGENT_RUN_ID}/")
  STATE=$(echo "$RESPONSE" | jq -r '.state')
  
  echo "  Attempt $((ATTEMPT+1)): State = $STATE"
  
  if [ "$STATE" = "completed" ] || [ "$STATE" = "failed" ] || [ "$STATE" = "cancelled" ]; then
    echo ""
    echo "✓ Run finished with state: $STATE"
    echo "  Full response:"
    echo "$RESPONSE" | jq '.'
    break
  fi
  
  ATTEMPT=$((ATTEMPT+1))
  sleep 1
done

if [ $ATTEMPT -eq $MAX_ATTEMPTS ]; then
  echo "⚠️  Run did not complete within ${MAX_ATTEMPTS} seconds"
  echo "  Current state: $STATE"
fi
echo ""

# ==========================================
# STEP 12: List Tool Executions
# ==========================================
echo "STEP 12: List Tool Executions for Run"
curl -s -X GET "${API_BASE}/tool-executions/?agent_run_id=${AGENT_RUN_ID}" | jq '.'
echo ""

# ==========================================
# STEP 13: List All Runs for Agent
# ==========================================
echo "STEP 13: List All Runs for Agent"
curl -s -X GET "${API_BASE}/agents/${AGENT_ID}/runs/" | jq '.'
echo ""

# ==========================================
# STEP 14: Health Check
# ==========================================
echo "STEP 14: Health Check"
curl -s -X GET "${API_BASE}/health" | jq '.'
echo ""

# ==========================================
# STEP 15: Get Organization Details
# ==========================================
echo "STEP 15: Get Organization Details"
curl -s -X GET "${API_BASE}/organizations/${ORGANIZATION_ID}/" | jq '.'
echo ""

# ==========================================
# STEP 16: Get Project Details
# ==========================================
echo "STEP 16: Get Project Details"
curl -s -X GET "${API_BASE}/projects/${PROJECT_ID}/" | jq '.'
echo ""

echo "=========================================="
echo "✓ Complete Flow Executed Successfully"
echo "=========================================="
echo ""
echo "Summary:"
echo "  Organization: $ORGANIZATION_ID"
echo "  Project:      $PROJECT_ID"
echo "  Agent:        $AGENT_ID"
echo "  Run:          $AGENT_RUN_ID"
echo ""
echo "Cleanup (optional):"
echo "  curl -X DELETE '${API_BASE}/agents/${AGENT_ID}/'"
echo "  curl -X DELETE '${API_BASE}/projects/${PROJECT_ID}/'"
echo "  curl -X DELETE '${API_BASE}/organizations/${ORGANIZATION_ID}/'"
echo ""
