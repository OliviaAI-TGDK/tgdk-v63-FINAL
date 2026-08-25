# FireTurtle VPN Protocol
# A 244-node global VPN using duo'd worm tunnels, triangulation, and quadrolineation.

import random
import math
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass
from enum import Enum
from .tgdk_sword import TGDKSword, Vector
import numpy as np

# Initialize TGDK Sword
tgdk_sword = TGDKSword()

# --- Constants ---
NUM_NODES = 244


# --- Enums ---
class TunnelStatus(Enum):
    INACTIVE = 0
    ACTIVE = 1
    COMPROMISED = 2


# --- Data Classes ---
@dataclass
class Coordinate:
    """Represents a 3D coordinate (latitude, longitude, altitude)."""
    lat: float
    lon: float
    alt: float = 0.0


@dataclass
class Node:
    """Represents a global VPN node."""
    node_id: int
    coordinate: Coordinate
    tunnels: List["WormTunnel"] = None
    
    def __post_init__(self):
        self.tunnels = []


@dataclass
class WormTunnel:
    """Represents a paired (duo'd) worm tunnel between two nodes."""
    tunnel_id: str
    node_a: Node
    node_b: Node
    status: TunnelStatus = TunnelStatus.INACTIVE
    encryption_key: str = ""


@dataclass
class DeltaProxy:
    """Handles triangulation and delta encoding for obfuscation."""
    nodes: List[Node]
    tunnels: List[WormTunnel]
    
    def triangulate(self, node_a: Node, node_b: Node, node_c: Node) -> Optional[Coordinate]:
        """
        Triangulate the position of a delta proxy using three nodes.
        Returns the interpolated coordinate or None if triangulation fails.
        """
        # Simplified triangulation logic (replace with actual math)
        lat = (node_a.coordinate.lat + node_b.coordinate.lat + node_c.coordinate.lat) / 3
        lon = (node_a.coordinate.lon + node_b.coordinate.lon + node_c.coordinate.lon) / 3
        alt = (node_a.coordinate.alt + node_b.coordinate.alt + node_c.coordinate.alt) / 3
        return Coordinate(lat, lon, alt)


@dataclass
class Quadrolineator:
    """Implements 4D interpolation for routing."""
    
    def interpolate_4d(
        self,
        point_a: Tuple[float, float, float, float],
        point_b: Tuple[float, float, float, float],
        t: float
    ) -> Tuple[float, float, float, float]:
        """
        Perform 4D linear interpolation between two points.
        Args:
            point_a: (x, y, z, time)
            point_b: (x, y, z, time)
            t: Interpolation factor (0.0 to 1.0)
        Returns:
            Interpolated 4D point.
        """
        return (
            point_a[0] + (point_b[0] - point_a[0]) * t,
            point_a[1] + (point_b[1] - point_a[1]) * t,
            point_a[2] + (point_b[2] - point_a[2]) * t,
            point_a[3] + (point_b[3] - point_a[3]) * t
        )


class FireTurtleVpnProtocol:
    def __init__(self):
        self.nodes: List[Node] = []
        self.tunnels: List[WormTunnel] = []
        self.delta_proxy = DeltaProxy(self.nodes, self.tunnels)
        self.quadrolineator = Quadrolineator()
        self.tgdk_sword = TGDKSword()

        # Define kernel, substrate, hostpids, and aggressors for TGDK Sword
        self.kernel = Vector([1.0, 0.5, 0.25])  # Example kernel
        self.substrate = Vector([0.5, 1.0, 0.5])  # Example substrate
        self.hostpids = [Vector([1.0, 0.0, 0.0]), Vector([0.0, 1.0, 0.0])]  # Example hostpids
        self.aggressors = [Vector([0.1, 0.1, 0.1]), Vector([0.2, 0.2, 0.2])]  # Example aggressors

    def initialize_nodes(self) -> None:
        """Initialize 244 nodes with TGDK Sword-transformed coordinates."""
        for node_id in range(NUM_NODES):
            # Generate random coordinates
            lat = np.random.uniform(-90, 90)
            lon = np.random.uniform(-180, 180)
            alt = np.random.uniform(0, 1000)

            # Create a coordinate vector
            coord_vector = Vector([lat, lon, alt])

            # Apply full TGDK Sword transformation with Kernel × Substrate × HostPIDs × Aggressors
            transformed_coord = self.tgdk_sword.apply_full_transformation(
                coord_vector,
                kernel=self.kernel,
                substrate=self.substrate,
                hostpids=self.hostpids,
                aggressors=self.aggressors
            )

            # Clamp transformed coordinates to valid ranges
            transformed_lat = max(-90, min(90, transformed_coord.components[0]))
            transformed_lon = max(-180, min(180, transformed_coord.components[1]))
            transformed_alt = max(0, transformed_coord.components[2])

            self.nodes.append(Node(node_id, Coordinate(transformed_lat, transformed_lon, transformed_alt)))

    def create_worm_tunnels(self, num_tunnels: int = 100) -> None:
        """Create random duo'd worm tunnels between nodes."""
        for tunnel_id in range(num_tunnels):
            node_a = random.choice(self.nodes)
            node_b = random.choice(self.nodes)
            if node_a == node_b:
                continue  # Avoid self-loops
            
            tunnel = WormTunnel(
                tunnel_id=f"tunnel_{tunnel_id}",
                node_a=node_a,
                node_b=node_b,
                status=TunnelStatus.ACTIVE,
                encryption_key=self._generate_encryption_key()
            )
            self.tunnels.append(tunnel)
            node_a.tunnels.append(tunnel)
            node_b.tunnels.append(tunnel)

    def _generate_encryption_key(self) -> str:
        """Generate a TGDK Sword-transformed encryption key for worm tunnels."""
        # Generate a random 16-character key
        raw_key = "".join(np.random.choice(list("ABCDEF0123456789"), size=16))

        # Convert key to a vector (e.g., ASCII values)
        key_vector = Vector([ord(c) for c in raw_key])

        # Apply full TGDK Sword transformation
        transformed_vector = self.tgdk_sword.apply_full_transformation(key_vector)

        # Convert back to a string
        transformed_key = "".join([chr(int(round(x)) % 256) for x in transformed_vector.components])
        return transformed_key
        
    def triangulate_proxy(self, node_ids: List[int]) -> Optional[Coordinate]:
        """
        Triangulate a delta proxy using three nodes by their IDs.
        """
        if len(node_ids) != 3:
            return None
        nodes = [self.nodes[i] for i in node_ids]
        return self.delta_proxy.triangulate(*nodes)

    def quadrolineate(
        self,
        point_a: Tuple[float, float, float, float],
        point_b: Tuple[float, float, float, float],
        t: float = 0.5
    ) -> Tuple[float, float, float, float]:
        """
        Perform quadrolineation (4D interpolation) between two points.
        """
        return self.quadrolineator.interpolate_4d(point_a, point_b, t)


# --- Example Usage ---
if __name__ == "__main__":
    protocol = FireTurtleVpnProtocol()
    protocol.initialize_nodes()
    protocol.create_worm_tunnels(num_tunnels=200)
    
    # Example: Triangulate a proxy using nodes 0, 1, 2
    proxy_coord = protocol.triangulate_proxy([0, 1, 2])
    print(f"Delta Proxy Coordinate: {proxy_coord}")
    
    # Example: Quadrolineate between two 4D points
    point_a = (0.0, 0.0, 0.0, 0.0)
    point_b = (10.0, 10.0, 10.0, 1.0)
    interpolated = protocol.quadrolineate(point_a, point_b, t=0.5)
    print(f"Quadrolineated Point: {interpolated}")
