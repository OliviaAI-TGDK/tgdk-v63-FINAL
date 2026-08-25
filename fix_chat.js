// fix_chat.js v8.5 SECURE - No client-side JWT bypass, BERT personalities + demeanor shifts
let CONFIG = {GOOGLE_CLIENT_ID: "", SUPPORT_EMAIL: "acquisitions@tgdk.io"};
let currentUser = null;
let currentPersonality = null;
let currentDemeanor = null;

async function loadConfig(){
  try {
    const res = await fetch('/api/config');
    if(res.ok){
      const cfg = await res.json();
      CONFIG = cfg;
      window.GOOGLE_CLIENT_ID = cfg.GOOGLE_CLIENT_ID;
      window.TGDK_CONFIG = cfg;
      console.log('[Config] Loaded, Google Client:', cfg.GOOGLE_CLIENT_ID?.slice(0,20)+'...');
    }
  } catch(e){
    console.warn('[Config] Failed to load', e);
  }
  // Always init Google even if config fails
  try{ initGoogle(); }catch(e){ console.warn(e); }
}

window.addEventListener("load", async () => {
  await loadConfig();
  if (!document.querySelector('script[src*="accounts.google.com/gsi/client"]')) {
    const s = document.createElement('script');
    s.src = "https://accounts.google.com/gsi/client";
    s.async = true; s.defer = true;
    s.onload = initGoogle;
    s.onerror = ()=>console.error('[Google] GSI failed to load');
    document.head.appendChild(s);
  }
  try {
    const saved = localStorage.getItem("tgdk_user");
    if(saved) {
      currentUser = JSON.parse(saved);
      console.log('[Auth] Restored user', currentUser.email);
    }
    const savedPers = localStorage.getItem("tgdk_personality");
    if(savedPers) currentPersonality = savedPers;
  } catch {}
  // Load personality taxonomy
  loadPersonalities();
});

function initGoogle(){
  if (typeof google === 'undefined' || !google.accounts) {
    console.log('[Google] SDK not ready, retry in 500ms');
    setTimeout(initGoogle, 500);
    return;
  }
  const cid = CONFIG.GOOGLE_CLIENT_ID || window.GOOGLE_CLIENT_ID || '${process.env.GOOGLE_CLIENT_ID}';
  if (!cid || !cid.includes(".apps.googleusercontent")) {
    console.warn('[Google] Invalid Client ID', cid);
    return;
  }
  try {
    google.accounts.id.initialize({ 
      client_id: cid, 
      callback: handleGoogleResponse, 
      auto_select: false,
      cancel_on_tap_outside: false,
      context: 'signin'
    });
    // Render white official Google buttons in all containers
    const containers = ["googleBtnContainer", "googleBtnContainerSignup"];
    containers.forEach(id=>{
      const el = document.getElementById(id);
      if(el){
        el.innerHTML='';
        try{
          google.accounts.id.renderButton(el, { theme: "outline", size: "large", width: 320, text: "continue_with", shape: "pill" });
          console.log('[Google] Rendered button in', id);
        }catch(e){ console.warn('Render failed for', id, e); }
      }
    });
    console.log('[Google] Initialized with', cid.slice(0,20)+'...');
  } catch(e){
    console.error('[Google] Init failed', e);
  }
}

async function handleGoogleResponse(response) {
  // If user is on Sign Up tab, require TOS
  const isSignupTab = document.getElementById('sPane')?.style.display !== 'none';
  if(isSignupTab){
    const tos = document.getElementById('tosCheckSignup')?.checked;
    if(!tos){
      const msgEl = document.getElementById('authMsg');
      if(msgEl) msgEl.textContent = 'Please agree to Terms of Service and Privacy Policy to sign up';
      if(typeof authMsg === 'function') authMsg('You must agree to Terms and Privacy Policy', true);
      return;
    }
  }

  const msgEl = document.getElementById('authMsg');
  try {
    if(msgEl) msgEl.textContent = 'Verifying Google account...';
    console.log('[Google] Credential received, verifying with backend...');
    
    const res = await fetch(`/api/auth/google`, {
      method: "POST", 
      headers: {"Content-Type": "application/json"}, 
      body: JSON.stringify({ id_token: response.credential })
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || data.error || "Login failed: "+res.status);
    }
    if(!data.email){
      throw new Error('No email in auth response');
    }
    loginSuccess(data);
    if(msgEl) msgEl.textContent = '';
  } catch (e) {
    console.error('[Google Auth] Failed', e);
    // SECURE: No fallback to client-side JWT decode - that was the vulnerability allowing FORGED_EMAIL bypass
    // We must NOT do atob(response.credential.split('.')[1]) here
    if(msgEl) msgEl.textContent = 'Google login failed: '+e.message;
    // Optional: show error toast
    if(typeof authMsg === 'function') authMsg('Google login failed: '+e.message, true);
  }
}

function loginSuccess(user) {
  currentUser = user;
  localStorage.setItem("tgdk_user", JSON.stringify(user));
  localStorage.setItem("tgdk_signed", "1");
  localStorage.setItem("tgdk_email", user.email);
  localStorage.setItem("tgdk_name", user.name || user.email.split('@')[0]);
  if(user.picture) localStorage.setItem("tgdk_picture", user.picture);
  if(user.api_key) localStorage.setItem("tgdk_api_key", user.api_key);
  
  // Close auth modal if exists
  const authBack = document.getElementById('authBack');
  if(authBack) authBack.classList.remove('open');
  
  // Update UI if function exists
  if(typeof updateAuth === 'function') updateAuth();
  if(typeof addMsg === 'function') addMsg('assistant', 'Welcome '+user.email+'! Signed in via Google OAuth.');
  
  console.log('[Auth] Login success', user.email);
}

// ===== BERT PERSONALITIES + DEMEANOR SHIFTS =====
let personalityTaxonomy = null;

async function loadPersonalities(){
  try{
    const res = await fetch('/api/personality/taxonomy');
    if(res.ok){
      personalityTaxonomy = await res.json();
      console.log('[Personality] Loaded', personalityTaxonomy.total_subcategories, 'subcategories');
      renderPersonalitySelector();
    }
  }catch(e){
    console.warn('[Personality] Failed to load taxonomy', e);
  }
}

function renderPersonalitySelector(){
  const container = document.getElementById('personalitySelector');
  if(!container || !personalityTaxonomy) return;
  
  container.innerHTML = '';
  for(const [cat, catData] of Object.entries(personalityTaxonomy.taxonomy)){
    const catDiv = document.createElement('div');
    catDiv.className = 'personality-category';
    catDiv.innerHTML = `<h4>${cat} (${catData.base_traits.join(', ')})</h4>`;
    
    for(const [sub, subData] of Object.entries(catData.subcategories)){
      const btn = document.createElement('button');
      btn.className = 'sbtn';
      btn.textContent = `${sub} - ${subData.demeanor}`;
      btn.title = subData.desc;
      btn.onclick = ()=>selectPersonality(`${cat}.${sub}`);
      if(currentPersonality === `${cat}.${sub}`) btn.classList.add('on');
      catDiv.appendChild(btn);
    }
    container.appendChild(catDiv);
  }
}

function selectPersonality(key){
  currentPersonality = key;
  localStorage.setItem('tgdk_personality', key);
  console.log('[Personality] Selected', key);
  // Update UI
  document.querySelectorAll('#personalitySelector .sbtn').forEach(b=>b.classList.remove('on'));
  event?.target?.classList?.add('on');
  // Classify current context
  if(typeof addMsg === 'function'){
    addMsg('assistant', `Personality set to ${key}. Demeanor shifts active.`);
  }
}

async function classifyTextForPersonality(text){
  try{
    const res = await fetch('/api/personality/bert-classify', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({text, top_k: 3})
    });
    if(!res.ok) return null;
    const data = await res.json();
    return data;
  }catch(e){
    console.warn('[BERT] Classify failed', e);
    return null;
  }
}

async function shiftDemeanor(targetEmotion, intensity=0.7, context=null){
  if(!currentPersonality){
    currentPersonality = localStorage.getItem('tgdk_personality') || 'analytical.architect';
  }
  try{
    const res = await fetch('/api/personality/demeanor-shift', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        base_personality: currentPersonality,
        target_emotion: targetEmotion,
        intensity,
        context
      })
    });
    if(!res.ok) throw new Error('Shift failed');
    const data = await res.json();
    currentDemeanor = data;
    console.log('[Demeanor] Shifted to', targetEmotion, data.shifted_parameters);
    return data;
  }catch(e){
    console.warn('[Demeanor] Shift failed', e);
    return null;
  }
}

// Enhanced sendChat wrapper with personality
async function sendChatWithPersonality(text){
  // Auto-classify if no personality set
  if(!currentPersonality && text){
    const classification = await classifyTextForPersonality(text);
    if(classification?.dominant_personality){
      currentPersonality = classification.dominant_personality.key;
      console.log('[BERT] Auto-selected personality', currentPersonality);
    }
  }
  
  // Detect emotion from text for demeanor shift
  const emotionMap = {
    excited: ['excited', 'amazing', 'wow', 'awesome'],
    calm: ['calm', 'peaceful', 'relax'],
    intense: ['urgent', 'critical', 'important', 'now'],
    warm: ['thanks', 'love', 'appreciate'],
    commanding: ['do it', 'must', 'required']
  };
  let detectedEmotion = 'calm';
  const lower = (text||'').toLowerCase();
  for(const [emo, keywords] of Object.entries(emotionMap)){
    if(keywords.some(k=>lower.includes(k))){
      detectedEmotion = emo;
      break;
    }
  }
  
  const shift = await shiftDemeanor(detectedEmotion, 0.6, text);
  
  // Call original Olivia API with personality context
  const payload = {
    prompt: text,
    personality: currentPersonality,
    emotion: detectedEmotion,
    demeanor: shift?.target_demeanor,
    nine_realms_mod: shift?.nine_realms_modulation
  };
  
  return payload;
}

// Expose for global use
window.TGDK = {
  getCurrentUser: ()=>currentUser,
  getPersonality: ()=>currentPersonality,
  getDemeanor: ()=>currentDemeanor,
  classifyText: classifyTextForPersonality,
  shiftDemeanor,
  selectPersonality,
  sendChatWithPersonality,
  logout: ()=>{
    localStorage.removeItem('tgdk_user');
    localStorage.removeItem('tgdk_signed');
    localStorage.removeItem('tgdk_email');
    currentUser = null;
    if(typeof updateAuth === 'function') updateAuth();
  }
};
