from goblin import Goblin, states, transition
from typing import Dict, Any

class GoblinWrapper:
    def __init__(self):
        self.workflows = {}

    def create_workflow(self, workflow_name: str, steps: Dict[str, Any]) -> str:
        """Dynamically create a workflow using Goblin."""
        workflow_id = f"{workflow_name}_{len(self.workflows)}"
        machine = Goblin()

        # Define states
        @states(machine)
        class States:
            idle = 0
            processing = 1
            completed = 2
            failed = 3

        # Define transitions
        for step_name, step_config in steps.items():
            @transition(
                machine,
                source=step_config.get("source", "idle"),
                target=step_config.get("target", "processing")
            )
            def dynamic_transition(self, **kwargs):
                task = step_config.get("task")
                data = kwargs.get("data", {})
                print(f"Executing step: {step_name} (Task: {task})")
                return {"step": step_name, "task": task, "data": data}

        self.workflows[workflow_id] = machine
        return workflow_id

    def run_workflow(self, workflow_id: str, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a workflow."""
        if workflow_id not in self.workflows:
            return {"error": "Workflow not found"}

        machine = self.workflows[workflow_id]
        machine.trigger("start", data=input_data)
        return {"status": "workflow started", "workflow_id": workflow_id}
