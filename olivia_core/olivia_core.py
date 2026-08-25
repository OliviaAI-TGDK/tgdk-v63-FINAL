from typing import Dict, Any, Optional
from .olivia_ai import OliviaAI
from .components.goblin_wrapper import GoblinWrapper
from .components.rag_indexer import RAGIndexer
from .components.fire_turtle import FireTurtle
from .components.helios_net import HeliosNet
from .components.tgdk_sword import TGDKSword
from .components.mirrorblade import Mirrorblade

class OliviaCore:
    def __init__(self):
        """Initialize all components and set up OliviaAI as the orchestrator."""
        # Initialize components
        self.goblin = GoblinWrapper()
        self.rag_indexer = RAGIndexer()
        self.fire_turtle = FireTurtle()
        self.helios_net = HeliosNet()
        self.tgdk_sword = TGDKSword()
        self.mirrorblade = Mirrorblade()

        # Initialize OliviaAI with Goblin as the sequencer
        self.olivia = OliviaAI(sequencer=self.goblin)

        # Inject dependencies into OliviaAI
        self.olivia.set_components(
            rag_indexer=self.rag_indexer,
            fire_turtle=self.fire_turtle,
            helios_net=self.helios_net,
            tgdk_sword=self.tgdk_sword,
            mirrorblade=self.mirrorblade
        )

        # Initialize FireTurtle nodes
        self.fire_turtle.initialize_nodes()

        # Set up secure transformation for helios.Net
        self.helios_net.set_transformer(self.tgdk_sword.apply_full_transformation)

    def process_task(self, task: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Route tasks to the appropriate component."""
        return self.olivia.process_call(task, data)

    def create_workflow(self, workflow_name: str, steps: Dict[str, Any]) -> str:
        """Dynamically create a workflow using Goblin."""
        workflow_id = self.goblin.create_workflow(workflow_name, steps)
        return workflow_id

    def run_workflow(self, workflow_id: str, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a dynamically created workflow."""
        return self.goblin.run_workflow(workflow_id, input_data)

    def chat_with_olivia(self, user_message: str) -> str:
        """Chat with OliviaAI for natural language task creation."""
        return self.olivia.chat_with_user(user_message)
