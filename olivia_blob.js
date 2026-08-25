
// OliviaAI Replit-Style Blob - Add to index.html <script>
// Creates morphing blob that reacts to thinking steps

class OliviaBlob {
  constructor(containerId = "olivia-blob") {
    this.container = document.getElementById(containerId);
    if (!this.container) {
      this.container = document.createElement("div");
      this.container.id = containerId;
      this.container.style.cssText = "width:120px;height:120px;position:relative;margin:20px auto;";
      document.body.prepend(this.container);
    }
    this.state = "idle";
    this.init();
  }
  
  init() {
    this.container.innerHTML = `
      <div id="blob-inner" style="
        width:100%;height:100%;border-radius:60% 40% 30% 70% / 60% 30% 70% 40%;
        background: linear-gradient(135deg, #8B5CF6, #00D4FF);
        transition: all 0.8s cubic-bezier(0.4,0,0.2,1);
        animation: blob-morph 8s ease-in-out infinite, blob-float 3s ease-in-out infinite;
        box-shadow: 0 0 40px rgba(139,92,246,0.4);
      "></div>
      <div id="blob-thinking" style="
        position:absolute;bottom:-30px;left:50%;transform:translateX(-50%);
        font-family:monospace;font-size:12px;color:#8B5CF6;white-space:nowrap;opacity:0;
        transition: opacity 0.3s;
      "></div>
      <style>
        @keyframes blob-morph {
          0%,100% { border-radius: 60% 40% 30% 70% / 60% 30% 70% 40%; }
          50% { border-radius: 30% 60% 70% 40% / 50% 60% 30% 60%; }
        }
        @keyframes blob-float {
          0%,100% { transform: translateY(0) scale(1); }
          50% { transform: translateY(-10px) scale(1.05); }
        }
        @keyframes blob-pulse {
          0%,100% { box-shadow: 0 0 40px rgba(139,92,246,0.4); }
          50% { box-shadow: 0 0 80px rgba(139,92,246,0.8); }
        }
      </style>
    `;
    this.inner = document.getElementById("blob-inner");
    this.text = document.getElementById("blob-thinking");
  }
  
  setThinking(step) {
    // step = {text, color, blob, scale}
    this.text.textContent = step.text;
    this.text.style.opacity = "1";
    this.text.style.color = step.color || "#8B5CF6";
    this.inner.style.background = `linear-gradient(135deg, ${step.color || "#8B5CF6"}, #00D4FF)`;
    this.inner.style.transform = `scale(${step.scale || 1.1})`;
    this.inner.style.animation = "blob-morph 2s ease-in-out infinite, blob-pulse 1s ease-in-out infinite";
    
    // Morph based on state
    const morphs = {
      analyzing: "60% 40% 80% 20% / 30% 70% 30% 70%",
      deciding: "30% 70% 20% 80% / 60% 40% 60% 40%",
      building: "50% 50% 50% 50% / 50% 50% 50% 50%",
      generating: "80% 20% 60% 40% / 40% 60% 40% 60%",
      happy: "60% 40% 30% 70% / 60% 30% 70% 40%"
    };
    if (morphs[step.blob]) {
      this.inner.style.borderRadius = morphs[step.blob];
    }
  }
  
  setHappy() {
    this.text.style.opacity = "0";
    this.inner.style.background = "linear-gradient(135deg, #00FF88, #00D4FF)";
    this.inner.style.animation = "blob-morph 8s ease-in-out infinite, blob-float 3s ease-in-out infinite";
    this.inner.style.transform = "scale(1)";
  }
  
  setConfused() {
    this.inner.style.background = "linear-gradient(135deg, #FF6B35, #F59E0B)";
    this.inner.style.animation = "blob-morph 0.5s ease-in-out infinite";
  }
}

// Usage:
// const blob = new OliviaBlob();
// fetch("/api/olivia", {method:"POST", body:JSON.stringify({prompt:"Build me a website"})})
//   .then(r=>r.json()).then(data=>{
//     data.thinking.forEach((step,i)=>{
//       setTimeout(()=>blob.setThinking(step), i*800);
//     });
//     setTimeout(()=>blob.setHappy(), data.thinking.length*800);
//   });

// For streaming:
// const es = new EventSource("/api/olivia/stream");
// es.onmessage = (e)=>{
//   const data = JSON.parse(e.data);
//   if (data.type==="thinking") blob.setThinking(data.step);
//   if (data.type==="token") appendToChat(data.content);
//   if (data.type==="done") blob.setHappy();
// };

