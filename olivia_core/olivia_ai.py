from typing import Dict, Any, List, Optional
import random

class OliviaAI:
    def __init__(self, sequencer):
        self.sequencer = sequencer
        self.calls_log: List[tuple] = []
        self.processing_status: str = "Idle"
        self.pressure_points: List[float] = []
        self.military_vector: Dict[str, Any] = {}
        self.tgdk_vector: Dict[str, Any] = {}

        # Component references (injected by OliviaCore)
        self.rag_indexer = None
        self.fire_turtle = None
        self.helios_net = None
        self.tgdk_sword = None
        self.mirrorblade = None

    def set_components(
        self,
        rag_indexer,
        fire_turtle,
        helios_net,
        tgdk_sword,
        mirrorblade
    ):
        """Inject dependencies for integration."""
        self.rag_indexer = rag_indexer
        self.fire_turtle = fire_turtle
        self.helios_net = helios_net
        self.tgdk_sword = tgdk_sword
        self.mirrorblade = mirrorblade

    def initialize_vectors(self):
        """Initialize Military and TGDK vectors."""
        self.military_vector = {
            "electrical_field_stability": True,
            "quantum_sync_status": False,
            "sequence_load": 0.0
        }
        self.tgdk_vector = {
            "electrical_field_stability": True,
            "quantum_sync_status": False,
            "sequence_load": 0.0
        }
        print("Vectors initialized.")

    def process_call(self, task: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Process tasks with integrated components."""
        print(f"Processing task '{task}' with data: {data}")
        self.calls_log.append((task, data))
        self.update_processing_status(f"Processing task '{task}'")

        # Route tasks to the appropriate component
        if task == "retrieve_context":
            context = self.rag_indexer.retrieve(data.get("query", ""))
            return {"context": context, "source": "RAGIndexer"}

        elif task == "secure_transmit":
            encrypted_data = self.helios_net.encrypt_data(data)
            self.fire_turtle.distribute_across_vectors(encrypted_data)
            return {"status": "transmitted securely via FireTurtle"}

        elif task == "store_data":
            encrypted_data = self.mirrorblade.encrypt(data)
            self.mirrorblade.store(encrypted_data, data.get("key", "default_key"))
            return {"status": "stored securely in Mirrorblade"}

        elif task == "transform_data":
            transformed_data = self.tgdk_sword.apply_full_transformation(data)
            return {"transformed_data": transformed_data}

        elif task == "create_workflow":
            workflow_id = self.sequencer.create_workflow(
                workflow_name=data.get("workflow_name", "custom_workflow"),
                steps=data.get("steps", {})
            )
            return {"workflow_id": workflow_id}

        else:
            # Default processing
            self.track_pressure_points(data)
            return {"status": f"Task '{task}' processed successfully"}

    def track_pressure_points(self, data: Dict[str, Any]):
        """Track pressure points based on input data."""
        self.pressure_points = [random.uniform(0, 1) for _ in range(len(data))]
        self.processing_status = "Analyzing Pressure Points"
        print(f"Pressure points: {self.pressure_points}")

    def update_processing_status(self, status: str):
        """Update the processing status."""
        self.processing_status = status

    def chat_with_user(self, user_message: str) -> str:
        """Handle chat interactions and dynamically create workflows."""
        # Parse user input to extract task and data
        task, data = self._parse_user_input(user_message)

        # Process the task
        response = self.process_call(task, data)

        # Format the response
        return f"OliviaAI: {response}"

    def _parse_user_input(self, user_message: str) -> tuple:
        """Parse user input into a task and data dictionary."""
        # Example: "Retrieve context for query: 'What is FireTurtle?'"
        if "retrieve context" in user_message.lower():
            query = user_message.split("query:")[-1].strip().strip("'\"")
            return "retrieve_context", {"query": query}

        elif "securely transmit" in user_message.lower():
            message = user_message.split("message:")[-1].strip().strip("'\"")
            return "secure_transmit", {"message": message}

        elif "store data" in user_message.lower():
            key = user_message.split("key:")[-1].split("content:")[0].strip().strip("'\"")
            content = user_message.split("content:")[-1].strip().strip("'\"")
            return "store_data", {"key": key, "content": content}

        elif "create workflow" in user_message.lower():
            workflow_name = user_message.split("workflow:")[-1].split("steps:")[0].strip().strip("'\"")
            steps_str = user_message.split("steps:")[-1].strip()
            steps = self._parse_steps(steps_str)
            return "create_workflow", {"workflow_name": workflow_name, "steps": steps}

        else:
            return "generic_task", {"input": user_message}

    def _parse_steps(self, steps_str: str) -> Dict[str, Any]:
        """Parse steps from a string into a dictionary."""
        # Example: "step1: retrieve_context, step2: secure_transmit"
        steps = {}
        for i, step in enumerate(steps_str.split(",")):
            step_name = f"step_{i+1}"
            step_task = step.strip().split(":")[-1].strip()
            steps[step_name] = {"task": step_task}
        return steps
