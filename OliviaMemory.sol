contract OliviaMemory {
  struct MemoryAnchor { string cid; bytes32 contentHash; uint256 timestamp; }
  mapping(address => MemoryAnchor[]) public userMemories;
  function anchorMemory(string cid, bytes32 contentHash, uint256 messageCount) external
  function getUserMemories(address user) view returns (MemoryAnchor[])
  function getLatestMemory(address user) view returns (MemoryAnchor)
  event MemoryAnchored(address indexed user, string cid, bytes32 indexed contentHash, ...)
}
