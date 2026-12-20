// Agent Local v2 - branchement de l'interface sur le noyau (via pywebview).
// Remplace l'ancienne tuyauterie JS : memes elements, memes styles.

const $ = (id) => document.getElementById(id);
const api = () => window.pywebview.api;
let celluleEnCours = {}, taches = [], plan = null, tours = 0, etatFinal = null, prefixeObjectif = "";
let debutMission = 0, chrono = null, filtre = 'all', autorisationEnCours = null;
let competenceChoisie = null, ficheAffichee = null, propositionProcedure = null;

// ---------- volets depliants (comme avant) ----------
document.querySelectorAll('.accordion-header').forEach((h) => {
  h.addEventListener('click', () => {
    const cible = $(h.dataset.target);
    if (!cible) return;
    cible.classList.toggle('open');
    h.classList.toggle('open');
  });
});

// ---------- flux reel : une colonne par agent (le chef), des lignes pensee / action / reponse ----------
let colonnes = {}, agentCourant = 'chef';
const TITRES = { chef: `<i class="fas fa-robot"></i> ${T('ui.agent_v2.agent_local_chef')}` };
function creerColonne(qui) {
  const col = document.createElement('div');
  col.className = 'flux-column';
  col.innerHTML = `<div class="flux-header">${TITRES[qui] || qui}</div><div class="flux-content"></div>`;
  $('live-stream-container').appendChild(col);
  colonnes[qui] = col;
  preparerSuivi(col);
  return col;
}
// Defilement (demande du 26/11/2026, l'agent va trop vite pour lire) : en bas, le flux suit le direct ;
// des que l'utilisateur remonte avec la molette, il reste ou il lit et un bouton « Revenir au direct » apparait.
function preparerSuivi(col) {
  const zone = col.querySelector('.flux-content');
  col.style.position = 'relative';
  zone.dataset.suivre = '1';
  const bouton = document.createElement('button');
  bouton.type = 'button';
  bouton.textContent = T('ui.agent_v2.revenir_au_direct');
  bouton.style.cssText = 'position:absolute;right:18px;bottom:14px;z-index:5;display:none;padding:6px 14px;'
    + 'border-radius:16px;border:1px solid #00ffaa;background:rgba(0,20,15,0.92);color:#00ffaa;cursor:pointer;'
    + 'font-size:13px;box-shadow:0 0 8px rgba(0,255,170,0.4)';
  col.appendChild(bouton);
  const enBas = () => zone.scrollHeight - zone.scrollTop - zone.clientHeight < 40;
  zone.addEventListener('scroll', () => {
    const suivre = enBas();
    zone.dataset.suivre = suivre ? '1' : '';
    bouton.style.display = suivre ? 'none' : '';
  });
  bouton.addEventListener('click', () => {
    zone.dataset.suivre = '1';
    bouton.style.display = 'none';
    zone.scrollTop = zone.scrollHeight;
  });
}
function preparerColonne() {
  $('live-stream-container').innerHTML = '';
  colonnes = {};
  creerColonne('chef');
}
const contenu = () => (colonnes[agentCourant] || creerColonne(agentCourant)).querySelector('.flux-content');

function nouvelleLigne(slot) {
  const row = document.createElement('div');
  row.className = 'flux-row';
  row.dataset.slot = slot;
  let cible = null;
  ['thought', 'action', 'response'].forEach((s) => {
    const c = document.createElement('div');
    c.classList.add('flux-cell', s === slot ? s : 'empty');
    if (s === slot) cible = c;
    row.appendChild(c);
  });
  appliquerFiltre(row);
  contenu().appendChild(row);
  return cible;
}

function ajouterTexte(slot, texte) {
  const cle = `${agentCourant}:${slot}`;
  if (!celluleEnCours[cle]) celluleEnCours[cle] = nouvelleLigne(slot);
  celluleEnCours[cle].textContent += texte;
  defiler();
}
function defiler() { const c = contenu(); if (c.dataset.suivre !== '') c.scrollTop = c.scrollHeight; }
function appliquerFiltre(row) { row.style.display = (filtre === 'all' || row.dataset.slot === filtre) ? '' : 'none'; }

document.querySelectorAll('.timeline-filters .filter-btn').forEach((b) => {
  b.addEventListener('click', () => {
    document.querySelectorAll('.timeline-filters .filter-btn').forEach((x) => x.classList.remove('active'));
    b.classList.add('active');
    filtre = b.dataset.filter;
    document.querySelectorAll('#live-stream-container .flux-row').forEach(appliquerFiltre);
  });
});

// ---------- panneau Mission ----------
const ICONES = { fait: '✓', 'en-cours': '●', 'a-faire': '○', bloque: '!', annule: '✕', 'a-verifier': '?' };
function badgeMission(texte, classe) { const b = $('mission-etat-badge'); b.textContent = texte; b.className = `mission-etat-badge ${classe}`; }
function dessinerTaches() {
  const liste = plan || taches;   // le plan annonce par l'agent, sinon ses actions au fil de l'eau
  const zone = $('mission-taches-liste');
  const fait = liste.filter((t) => t.etat === 'fait').length;
  document.querySelector('.mission-taches-titre span').textContent = plan ? T('ui.agent_v2.plan_de_la_mission') : T('ui.agent_v2.actions_realisees');
  document.querySelector('.mission-taches-progression').textContent = liste.length ? `${fait}/${liste.length}` : '';
  zone.innerHTML = liste.length ? liste.map((t) => `
    <div class="mission-tache-item ${t.etat}"><div class="tache-indicateur ${t.etat}">${ICONES[t.etat]}</div>
    <div class="tache-contenu"><div class="tache-titre">${echapper(t.titre)}</div>
    ${t.detail ? `<div class="tache-description">${echapper(t.detail)}</div>` : ''}</div></div>`).join('')
    : `<div class="taches-vide"><i class="fas fa-list"></i><span>${T('ui.agent_v2.aucune_action_pour_l_instant')}</span></div>`;
  document.querySelector('.mission-timeline').innerHTML = liste.map((t, i) =>
    `<div class="timeline-etape ${t.etat}" title="${echapper(t.titre)}"><span class="etape-numero">${i + 1}</span></div>`).join('');
  $('mission-progression').textContent = liste.length ? `${Math.round(100 * fait / liste.length)}%` : '0%';
  $('mission-etapes').textContent = tours;
}
function etapeSuivanteEnCours() {
  if (!plan || plan.some((e) => e.etat === 'en-cours')) return;
  const suivante = plan.find((e) => e.etat === 'a-faire');
  if (suivante) suivante.etat = 'en-cours';
}
function echapper(s) { const d = document.createElement('div'); d.textContent = String(s ?? ''); return d.innerHTML; }

// ---------- statut de l'agent ----------
function statutAgent(texte, classe, qui = 'chef') {
  const s = document.querySelector(`#agents-list [data-agent="${qui}"] .agent-status`);
  if (s) { s.textContent = texte; s.className = `agent-status ${classe}`; }
}

// ---------- autorisations : la fenetre de confirmation existante ----------
function ouvrirAutorisation(ev) {
  autorisationEnCours = ev.id;
  $('confirm-agent-name').textContent = T('ui.agent_v2.agent_local');
  $('confirm-action-type').textContent = `${ev.serveur} › ${ev.outil}`;
  $('confirm-action-params').textContent = JSON.stringify(ev.arguments, null, 2);
  $('confirm-always-btn').hidden = !ev.toujours;   // « Toujours pour ce geste » (29/11/2026)
  $('confirm-mission-btn').hidden = !ev.mission;   // 8w : « Autoriser toute la mission » (06/12/2026)
  const m = ev.mission;
  const resume = m ? `<div class="accord-mission">`
    + (m.contrat ? `<div><b>${T('ui.agent_v2.contrat')}</b><br>${echapper(m.contrat).replace(/\n/g, '<br>')}</div>` : '')
    + (m.plan && m.plan.length ? `<div><b>${T('ui.agent_v2.plan')}</b><ol>${m.plan.map((e) => `<li>${echapper(e)}</li>`).join('')}</ol></div>` : '')
    + `<div><b>${T('ui.agent_v2.toute_la_mission_plus_aucun')}</b><ul>`
    + m.a_part.map((e) => `<li>${echapper(e)}</li>`).join('') + '</ul></div></div>' : '';
  document.querySelector('.modal-warning-footer').innerHTML =
    `<strong>${echapper(ev.motif || T('ui.agent_v2.cette_action_modifie_quelque_chose'))}</strong> ${T('ui.agent_v2.tu_autorises_v1', {v1: resume})}`;
  $('confirmation-modal').classList.remove('hidden');
  statutAgent(T('ui.agent_v2.attend_ton_accord'), 'status-active');
  badgeMission(T('ui.agent_v2.en_attente'), 'attente');
}
function repondre(accord) {
  if (!autorisationEnCours) return;
  api().repondre_autorisation(autorisationEnCours, accord);
  autorisationEnCours = null;
  $('confirmation-modal').classList.add('hidden');
  statutAgent(T('ui.agent_v2.travaille'), 'status-working');
  badgeMission(T('ui.agent_v2.en_cours'), 'en-cours');
}
$('confirm-approve-btn').addEventListener('click', () => repondre(true));
$('confirm-always-btn').addEventListener('click', () => repondre('toujours'));
$('confirm-mission-btn').addEventListener('click', () => repondre('mission'));
$('confirm-deny-btn').addEventListener('click', () => repondre(false));
window.closeConfirmationModal = () => repondre(false);

// ---------- question unique (27/11/2026) : une carte dans le fil, distincte de la fenetre d'accord ----------
let questionEnCours = null;
const placeholderOrigine = $('chat-input').placeholder;
const PLACEHOLDER_GUIDAGE = T('ui.agent_v2.ecris_ici_pour_guider_lagent');
let missionGuidable = false;   // mission de l'utilisateur en cours : la saisie sert au guidage (27/11/2026)
const SOURCES_QUESTION = { bouton: T('ui.agent_v2.ta_reponse'), libre: T('ui.agent_v2.ta_reponse'), delai: T('ui.agent_v2.sans_reponse_conseil_pris'),
  automatique: T('ui.agent_v2.mission_sans_toi_conseil_pris'), appris: T('ui.agent_v2.deja_tranche_par_toi') };
function fermerQuestion(id) {
  const c = $(`question-${id}`);
  if (c) c.querySelectorAll('button').forEach((b) => { b.disabled = true; });
}
function afficherQuestion(ev) {
  if (ev.etat === 'refusee') { nouvelleLigne('action').textContent = `${T('ui.agent_v2.question_non_posee_v1', {v1: ev.texte})}`; defiler(); return; }
  if (ev.etat === 'posee') {
    questionEnCours = ev.id;
    const c = nouvelleLigne('response');
    c.id = `question-${ev.id}`;
    c.classList.add('question-carte');
    c.innerHTML = `<strong>❓ ${echapper(ev.question)}</strong>${ev.pourquoi ? `<br><small>${echapper(ev.pourquoi)}</small>` : ''}`
      + `<div class="question-choix"></div><small>${T('ui.agent_v2.ou_ecris_ta_reponse_ci')}</small>`;
    ev.choix.forEach((choix, i) => {
      const b = document.createElement('button');
      b.className = `question-bouton${i === 0 ? ' conseille' : ''}`;
      b.textContent = i === 0 ? `${T('ui.agent_v2.v1_conseille', {v1: choix})}` : choix;
      b.addEventListener('click', () => api().repondre_question(ev.id, choix, 'bouton'));
      c.querySelector('.question-choix').appendChild(b);
    });
    $('chat-send').disabled = false;
    $('chat-input').placeholder = T('ui.agent_v2.ta_reponse_a_la_question');
    statutAgent(T('ui.agent_v2.attend_ta_reponse'), 'status-active');
    badgeMission(T('ui.agent_v2.question'), 'attente');
    defiler(); return;
  }
  fermerQuestion(ev.id);   // repondue : bouton, texte libre, delai, mission sans l'utilisateur ou choix deja appris
  if (questionEnCours === ev.id) {
    questionEnCours = null;
    $('chat-send').disabled = !missionGuidable;
    $('chat-input').placeholder = missionGuidable ? PLACEHOLDER_GUIDAGE : placeholderOrigine;
    statutAgent(T('ui.agent_v2.travaille'), 'status-working');
    badgeMission(T('ui.agent_v2.en_cours'), 'en-cours');
  }
  nouvelleLigne('action').textContent = `❓ ${ev.question}\n→ ${ev.reponse} (${SOURCES_QUESTION[ev.source] || ev.source})`
    + (ev.appris ? `${T('ui.agent_v2.n_choix_appris_v1', {v1: ev.appris})}` : '');
  defiler();
}

// ---------- voix : les phrases arrivent en mp3 et sont jouees dans l'ordre ----------
const fileAudio = [];
let audioEnCours = null;
// Le voyant Audio (12/12/2026) : vert = lecture, orange = phrase en preparation (voix nommee), rouge = phrase sautee
// ou voix en erreur, eteint = au repos ou Muet. La synthese envoie son etat (« voix_etat ») ; la lecture est vue ici.
let synthese = { etat: 'repos', voix: '', texte: '' };
function voyantAudio() {
  const p = $('global-audio-led');
  if (!p) return;
  const muet = $('audio-output-mode') && !$('audio-output-mode').value;
  const [couleur, titre] = audioEnCours ? ['0, 255, 170', `${T('ui.agent_v2.lecture_a_voix_haute_en', {v1: synthese.voix ? ' (' + synthese.voix + ')' : ''})}`]
    : muet ? ['', T('ui.agent_v2.voix_coupee_muet')]
    : synthese.etat === 'prepare' ? ['255, 170, 0', `${T('ui.agent_v2.voix_v1_phrase_en_preparation', {v1: synthese.voix})}`]
    : synthese.etat === 'erreur' ? ['255, 68, 102', synthese.texte || T('ui.agent_v2.voix_en_erreur_le_texte')]
    : ['', `${T('ui.agent_v2.voix_au_repos_v1', {v1: synthese.voix ? ' (' + synthese.voix + ')' : ''})}`];
  p.style.boxShadow = couleur ? `0 0 10px 2px rgba(${couleur}, 0.7)` : '';
  p.title = titre;
}
function etatVoix(ev) {
  synthese = { etat: ev.etat, voix: ev.voix || synthese.voix, texte: ev.texte || '' };
  voyantAudio();
}
function jouerSuivant() {
  if (audioEnCours || !fileAudio.length) { if (!audioEnCours) voyantAudio(); return; }
  const morceau = fileAudio.shift();   // { audio, format } : mp3 de la voix principale ou wav de la voix de secours
  audioEnCours = new Audio(`data:audio/${morceau.format === 'wav' ? 'wav' : 'mpeg'};base64,${morceau.audio}`);
  voyantAudio();
  const suite = () => { audioEnCours = null; jouerSuivant(); };
  audioEnCours.onended = suite;
  audioEnCours.onerror = suite;
  audioEnCours.play().catch(suite);
}
function couperVoix() {
  fileAudio.length = 0;
  if (audioEnCours) { audioEnCours.pause(); audioEnCours = null; }
  synthese.etat = 'repos';
  voyantAudio();
}
async function preparerSelecteurVoix() {
  const sel = $('audio-output-mode');
  const r = await api().voix_reglages();
  sel.innerHTML = Object.entries(r.choix).map(([id, nom]) => `<option value="${id}">${echapper(nom)}</option>`).join('')
    + `<option value="">${T('ui.agent_v2.muet')}</option>`;
  sel.value = r.nom;
  sel.onchange = () => { if (!sel.value) couperVoix(); api().regler_voix(sel.value); voyantAudio(); };
  voyantAudio();
}

// Veille de ninfer (27/11/2026) : apres 8 min sans demande, la carte graphique est rendue. Toutes les 30 s, « Au repos »
// devient « En veille » (et l'inverse) ; les autres etats (Travaille, Erreur...) ne sont jamais touches.
async function surveillerVeille() {
  const statut = document.querySelector('#agents-list [data-agent="chef"] .agent-status');
  if (!statut || ![T('ui.agent_v2.au_repos'), T('ui.agent_v2.en_veille')].includes(statut.textContent)) return;
  const m = await api().moteur_etat();
  statut.textContent = m.veille ? T('ui.agent_v2.en_veille') : T('ui.agent_v2.au_repos');
  statut.title = m.veille ? T('ui.agent_v2.le_modele_dort_la_carte') : '';
}

// ---------- moteur du modele : ninfer ou llama.cpp (version 1.1.0) ----------
// Affiche seulement quand les deux moteurs sont installes ; change de moteur pour la session en cours.
const NOMS_MOTEURS = { ninfer: 'ninfer', llama: 'llama.cpp' };
function nomDuChef(moteur) {
  return T('ui.agent_v2.chef_modele_local') + (moteur ? ` · ${NOMS_MOTEURS[moteur] || moteur}` : '');
}
function preparerSelecteurMoteur(actif) {
  const bloc = document.createElement('div');
  bloc.className = 'audio-output-selector';
  bloc.title = T('ui.agent_v2.moteur_aide');
  bloc.innerHTML = `<label for="moteur-chef">${T('ui.agent_v2.moteur')}</label>
    <select id="moteur-chef"><option value="ninfer">ninfer</option><option value="llama">llama.cpp</option></select>`;
  document.querySelector('.audio-controls').appendChild(bloc);
  const sel = $('moteur-chef');
  sel.value = actif || 'ninfer';
  sel.dataset.actif = actif || '';
  sel.onchange = async () => {
    if (sel.value === sel.dataset.actif) return;
    const r = await api().changer_moteur(sel.value);
    if (!r.ok) {
      sel.value = sel.dataset.actif || 'ninfer';
      nouvelleLigne('response').textContent = `⚠ ${r.raison}`; defiler();
      return;
    }
    sel.disabled = true;
  };
}
function majMoteur(ev) {
  nouvelleLigne('response').textContent = (ev.etat === 'erreur' ? '⚠ ' : '⚙ ') + ev.texte; defiler();
  const statut = document.querySelector('#agents-list [data-agent="chef"] .agent-status');
  if (ev.etat === 'chargement') { if (statut) statut.textContent = T('ui.agent_v2.moteur_change'); return; }
  const sel = $('moteur-chef');
  if (sel) { sel.disabled = false; sel.value = ev.actif || sel.dataset.actif || 'ninfer'; sel.dataset.actif = ev.actif || ''; }
  const nom = document.querySelector('#agents-list [data-agent="chef"] .agent-name');
  if (nom) nom.textContent = nomDuChef(ev.actif);
  if (statut) statut.textContent = ev.actif ? T('ui.agent_v2.au_repos') : T('ui.agent_v2.moteur_arrete');
}

// ---------- jauge de la memoire du modele (remplie a chaque reflexion, videe par une nouvelle conversation) ----------
function preparerJaugeMemoire() {
  const place = document.querySelector('.audio-controls');
  if (!place || $('jauge-memoire')) return;
  const jauge = document.createElement('div');
  jauge.id = 'jauge-memoire';
  jauge.className = 'service-status-pill';
  jauge.style.cssText = 'gap:8px;min-width:190px';
  jauge.innerHTML = `<i class="fas fa-memory"></i><span class="pill-label">${T('ui.agent_v2.memoire')}</span>
    <span style="flex:1;height:6px;min-width:60px;border-radius:3px;background:rgba(255,255,255,0.12);overflow:hidden">
      <span id="jauge-memoire-barre" style="display:block;height:100%;width:0%;border-radius:3px;transition:width .4s,background .4s"></span></span>
    <span id="jauge-memoire-texte" class="pill-label">0 %</span>`;
  place.prepend(jauge);
  majJaugeMemoire(0, 0);
}
function majJaugeMemoire(jetons, limite) {
  if (!$('jauge-memoire-barre')) preparerJaugeMemoire();   // jamais creee (demarrage en partie rate) : creee ici
  if (!$('jauge-memoire-barre')) return;
  const pct = limite ? Math.min(100, Math.round(100 * jetons / limite)) : 0;
  const couleur = pct < 60 ? '#00ffaa' : pct < 85 ? '#ffaa00' : '#ff4466';
  const barre = $('jauge-memoire-barre');
  barre.style.width = `${Math.max(pct, jetons ? 1 : 0)}%`;
  barre.style.background = couleur;
  barre.style.boxShadow = `0 0 6px ${couleur}`;
  $('jauge-memoire-texte').textContent = `${pct} %`;
  $('jauge-memoire-texte').style.color = couleur;
  $('jauge-memoire').title = limite
    ? `${T('ui.agent_v2.memoire_du_modele_v1_jetons', {v1: jetons.toLocaleString(LANGUE), v2: limite.toLocaleString(LANGUE)})}`
      + (pct >= 85 ? T('ui.agent_v2.presque_pleine_pense_au_bouton') : '')
    : T('ui.agent_v2.memoire_du_modele_vide_conversation');
}

// ---------- jauge de chauffe de la carte du modele (29/11/2026, chauffe.py) : a cote de la memoire, au repos 1 fois par minute ----------
function preparerJaugeChauffe() {
  const jauge = document.createElement('div');
  jauge.id = 'jauge-chauffe';
  jauge.className = 'service-status-pill';
  jauge.style.cssText = 'gap:8px';
  jauge.innerHTML = `<i class="fas fa-temperature-half"></i><span id="jauge-chauffe-carte" class="pill-label">${T('ui.agent_v2.gpu')}</span>
    <span id="jauge-chauffe-texte" class="pill-label">…</span>`;
  const voisine = $('jauge-memoire');
  if (voisine) voisine.after(jauge); else document.querySelector('.audio-controls')?.prepend(jauge);
  majJaugeChauffe({ attente: true });
}
function majJaugeChauffe(ev) {
  const texte = $('jauge-chauffe-texte');
  if (!texte) return;
  let valeur = '—', couleur = '#8899aa', titre;
  if (ev.carte && $('jauge-chauffe-carte')) $('jauge-chauffe-carte').textContent = ev.carte;
  if (ev.attente) titre = T('ui.agent_v2.premiere_mesure_dans_moins_d');
  else if (ev.repos) { valeur = 'veille'; titre = T('ui.agent_v2.modele_en_veille_ou_arrete'); }
  else if (ev.indisponible) { valeur = '?'; titre = T('ui.agent_v2.mesure_indisponible_librehardwaremonitor_ne_repond'); }
  else {
    const m = Math.round(ev.memoire);
    valeur = `${m} °C`;
    couleur = m < 88 ? '#00ffaa' : m < 94 ? '#ffaa00' : '#ff4466';
    titre = `${T('ui.agent_v2.memoire_de_la_carte_du', {v1: m})}` + (ev.puce != null ? T('ui.agent_v2.puce_c', {n: Math.round(ev.puce)}) : '')
      + (ev.puissance != null ? ` · ${Math.round(ev.puissance)} W` : '')
      + `${T('ui.agent_v2.na_partir_de_94_c', {v1: ev.pause})}`;
  }
  texte.textContent = valeur;
  texte.style.color = couleur;
  $('jauge-chauffe').title = titre;
}

// ---------- evenements venus du noyau ----------
// Une erreur d'affichage ne remonte jamais au noyau (12/12/2026 : une jauge absente avait arrete une mission, prise
// pour une panne du modele) : elle est notee dans la console, et les autres evenements du lot sont traites.
window.agentEvenement = (lot) => lot.forEach((ev) => {
  try { traiter(ev); } catch (err) { console.error(`${T('ui.agent_v2.affichage_de_v1_impossible', {v1: ev && ev.type})}`, err); }
});

function traiter(ev) {
  agentCourant = ev.agent || 'chef';   // chaque evenement va dans la colonne de son agent
  switch (ev.type) {
    case 'memoire': majJaugeMemoire(ev.jetons, ev.limite); break;
    case 'moteur': majMoteur(ev); break;
    case 'voix': if (synthese.etat === 'prepare') synthese.etat = 'repos';
      fileAudio.push({ audio: ev.audio, format: ev.format || 'mpeg' }); jouerSuivant(); break;
    case 'voix_etat': etatVoix(ev); break;
    case 'voix_stop': couperVoix(); break;
    case 'voix_erreur': nouvelleLigne('response').textContent = `🔇 ${ev.texte}`; defiler(); break;
    case 'taches_maj': chargerTaches(); break;
    case 'artefact_partiel': window.Artefacts.partiel(ev); break;
    case 'artefact': {
      window.Artefacts.afficher({ ...ev, type: ev.genre });
      const c = nouvelleLigne('response');
      c.textContent = `${T('ui.agent_v2.artefact_v1_v_v2_clique', {v1: ev.titre, v2: ev.version})}`;
      c.style.cursor = 'pointer';
      c.addEventListener('click', () => window.Artefacts.ouvrir(ev.id));
      defiler(); break;
    }
    case 'telegram': nouvelleLigne('action').textContent = ev.texte; defiler(); break;
    case 'a_verifier': nouvelleLigne('response').textContent = ev.texte; defiler(); break;   // 8p : geste coupé par Stop
    case 'conversation_reprise':
      afficherConversation(ev.messages);
      nouvelleLigne('response').textContent = ev.file ? 'Mission #' + ev.file : T('ui.agent_v2.reprise_de_la_mission_interrompue');
      chargerHistorique(); break;
    case 'nouvelle_conversation':
      preparerColonne(); celluleEnCours = {}; majJaugeMemoire(0, 0);
      nouvelleLigne('response').textContent = T('ui.agent_v2.nouvelle_conversation_demandee_depuis_le');
      setTimeout(chargerHistorique, 300); break;
    case 'refus_auto': nouvelleLigne('action').textContent = `⛔ ${ev.texte} (${ev.outil})`; defiler(); break;
    case 'rapport_du_soir': nouvelleLigne('response').textContent = ev.texte; defiler(); break;   // 8h
    case 'contrat': {   // 8h : le contrat de mission, écrit par le programme (un « oui » ne le change jamais)
      const lignes = [(prefixeObjectif || '') + ev.objectif];
      if (ev.livrables && ev.livrables.length) lignes.push(T('ui.agent_v2.a_la_fin') + ev.livrables.join(' ; '));
      if (ev.interdits && ev.interdits.length) lignes.push('Interdit : ' + ev.interdits.join(' ; '));
      if (ev.precisions && ev.precisions.length) lignes.push(T('ui.agent_v2.precisions') + ev.precisions.join(' ; '));
      $('mission-objectif-texte').textContent = lignes.join('\n'); break;
    }
    case 'mission_etat': etatFinal = ev.etat; break;   // inachevee, ou attente d'une reponse de l'utilisateur (8f)
    case 'file_maj': actualiserFile().catch(() => fileInfo(T('ui.agent_v2.file_indisponible'))); break;
    case 'mission_differee':
      fileInfo(ev.texte); ouvrirFile(true); badgeMission(T('ui.agent_v2.en_attente'), 'en-cours'); break;
    case 'debut_mission':
      taches = []; plan = null; tours = 0; debutMission = Date.now(); etatFinal = null;
      prefixeObjectif = ev.planifiee ? `⏰ ${ev.planifiee} — ` : '';
      $('mission-objectif-texte').textContent = prefixeObjectif + ev.texte;
      if (ev.planifiee) { nouvelleLigne('response').textContent = `${T('ui.agent_v2.tache_planifiee_v1', {v1: ev.planifiee})}`; defiler(); }
      if (ev.telephone) { const c = nouvelleLigne('response'); c.textContent = `📱 ${ev.texte}`; c.style.opacity = '0.75'; defiler(); }
      badgeMission(T('ui.agent_v2.en_cours'), 'en-cours'); statutAgent(T('ui.agent_v2.travaille'), 'status-working');
      reinitialiserPause(ev.pause_possible === true);
      // guidage : la saisie reste ouverte pendant une mission de l'utilisateur (jamais pendant une mission sans lui)
      missionGuidable = !ev.planifiee && ev.pause_possible === true;
      $('chat-send').disabled = !missionGuidable;
      if (missionGuidable) $('chat-input').placeholder = PLACEHOLDER_GUIDAGE;
      clearInterval(chrono);
      chrono = setInterval(() => { $('mission-duree').textContent = `${Math.round((Date.now() - debutMission) / 1000)} s`; }, 500);
      dessinerTaches(); break;
    case 'aiguillage': {   // la voie choisie par le programme (27/11/2026)
      const voies = { rapide: T('ui.agent_v2.voie_rapide'), normale: T('ui.agent_v2.voie_normale'), difficile: T('ui.agent_v2.voie_difficile'),
                      directe: T('ui.agent_v2.reponse_directe') };
      nouvelleLigne('action').textContent = `${voies[ev.voie] || ev.voie} · ${ev.raison}`;
      defiler(); break;
    }
    case 'duree_annoncee':   // la duree annoncee (28/11/2026) : une indication tiree des missions semblables
    case 'chauffe_ligne':    // la chauffe de la carte du modele (29/11/2026) : fin de mission, pause et reprise
    case 'temps_ligne':      // où est parti le temps de la mission (9M, 17/12/2026) : fenêtre seulement
    case 'outils_choisis':   // le tri des outils (29/11/2026) : base + tiroirs, ajout, liste complete remise
    case 'plan_cloud':       // la verification finale par le cloud (lignes de mcp_cloud et d'agent.py)
    case 'procedure':        // les lectures d'une procedure validee, faites par le programme (9F, 13/12/2026)
    case 'ou_en_es':         // « tu en es ou ? » (8e, 30/11/2026) : la reponse du programme, pendant la mission
      nouvelleLigne('action').textContent = ev.texte;
      defiler(); break;
    case 'chauffe': majJaugeChauffe(ev); break;
    case 'pause_demandee':
      $('btn-mission-pause').disabled = true;
      $('btn-mission-pause').textContent = T('ui.agent_v2.pause_demandee');
      badgeMission(T('ui.agent_v2.pause_demandee_2'), 'attente'); break;
    case 'mission_pausee':
      $('btn-mission-pause').textContent = T('ui.agent_v2.en_pause');
      $('mission-reprise').hidden = false;
      $('mission-consigne').focus();
      statutAgent(T('ui.agent_v2.en_pause'), 'status-active');
      badgeMission(T('ui.agent_v2.en_pause'), 'attente'); break;
    case 'mission_reprise':
      reinitialiserPause(true);
      statutAgent(T('ui.agent_v2.travaille'), 'status-working');
      badgeMission(T('ui.agent_v2.en_cours'), 'en-cours');
      if (ev.consigne) {
        nouvelleLigne('action').textContent = `${T('ui.agent_v2.consigne_pour_la_suite_v1', {v1: ev.consigne})}`;
        defiler();
      }
      break;
    case 'procedure_proposee':
      propositionProcedure = ev;
      afficherProcedure();
      nouvelleLigne('action').textContent = `${T('ui.agent_v2.procedure_proposee_pour_v1_consulte', {v1: ev.nom})}`;
      defiler(); break;
    case 'tour':
      Object.keys(celluleEnCours).filter((k) => k.startsWith(`${agentCourant}:`)).forEach((k) => delete celluleEnCours[k]);
      if (agentCourant === 'chef') { tours = ev.numero; $('mission-etapes').textContent = tours; }
      break;
    case 'plan':
      plan = ev.etapes.map((t) => ({ titre: t, etat: 'a-faire' }));
      etapeSuivanteEnCours();
      nouvelleLigne('action').textContent = T('ui.agent_v2.plan_annonce') + ev.etapes.map((t, i) => `${i + 1}. ${t}`).join('\n');
      dessinerTaches(); defiler(); break;
    case 'etape': {
      const e = plan && plan[ev.numero - 1];
      if (e) {
        e.etat = { reussi: 'fait', echoue: 'bloque', a_confirmer: 'a-verifier' }[ev.etat] || (ev.echec ? 'bloque' : 'fait');
        e.detail = (ev.note || '') + (ev.contournement ? T('ui.agent_v2.avec_contournement') : '');
        etapeSuivanteEnCours();
      }
      nouvelleLigne('action').textContent = `${ev.echec ? '!' : ev.etat === 'a_confirmer' ? '?' : '✓'} ${T('ui.agent_v2.etape_n', {n: ev.numero})}${e ? ` : ${e.titre}` : ''}${ev.contournement ? T('ui.agent_v2.fait_avec_contournement') : ''}${ev.note ? `\n${ev.note}` : ''}`;
      dessinerTaches(); defiler(); break;
    }
    case 'rappel': {
      const c = nouvelleLigne('action');
      c.textContent = ev.souvenirs.length
        ? `${T('ui.agent_v2.rappel_du_carnet_v1_souvenir', {v1: ev.souvenirs.length})}` + ev.souvenirs.map((s) => `• ${s.texte}`).join('\n')
        : T('ui.agent_v2.rappel_du_carnet_rien_de');
      if (ev.competences && ev.competences.length) {
        c.textContent += T('ui.agent_v2.competence_s_a_suivre') + ev.competences.map((f) => f.nom).join(', ');
      }
      if (ev.outils && ev.outils.length) c.textContent += T('ui.agent_v2.outil_s_forge_s_utiles') + ev.outils.join(', ');
      if (ev.exemple) c.textContent += `${T('ui.agent_v2.n_exemple_suivi_mission_semblable', {v1: ev.exemple})}`;
      defiler(); break;
    }
    case 'apprentissage': afficherRelecture(ev); break;
    case 'reve': afficherReve(ev); break;
    case 'exploration': afficherExploration(ev); break;
    case 'banc': afficherBanc(ev); break;
    case 'preparation': afficherPreparation(ev.texte); break;
    case 'outils_branches': outilsBranches(ev); break;
    case 'lecons_maj': chargerLecons(); chargerCarnet(); chargerCompetences(); break;
    case 'absent': montrerAbsent(ev.actif); break;
    case 'accords_maj': chargerAccords(); break;
    case 'reflexion': ajouterTexte('thought', ev.texte); break;
    case 'texte': ajouterTexte('response', ev.texte); break;
    case 'reponse': $('btn-mission-pause').disabled = true; break;
    case 'appel_outil': {
      const c = nouvelleLigne('action');
      c.textContent = `${ev.serveur === 'competences' ? '📘' : '🔧'} ${ev.serveur} › ${ev.outil}${ev.niveau === 'demander' ? `  (${T('ui.agent_v2.autorisation_requise')})` : ''}\n${JSON.stringify(ev.arguments)}`;
      c.id = `appel-${ev.id}`;
      taches.push({ id: ev.id, titre: `${ev.agent ? '🤝 ' : ''}${ev.serveur} › ${ev.outil}`, etat: 'en-cours' });
      dessinerTaches(); defiler(); break;
    }
    case 'demande_autorisation': {
      if (!ev.absent) { ouvrirAutorisation(ev); break; }
      // 8g : l'utilisateur absent, aucune fenetre qui attend un clic : une ligne d'information, la demande part sur Telegram
      const c = $(`appel-${ev.id}`) || nouvelleLigne('action');
      c.textContent += `${T('ui.agent_v2.n_accord_demande_sur_telegram', {v1: ev.serveur, v2: ev.outil})}`;
      defiler(); break;
    }
    case 'question': afficherQuestion(ev); break;
    case 'autorisation': {
      if (ev.attente) {   // l'utilisateur absent : demande partie sur Telegram ; on peut aussi repondre ici
        if (autorisationEnCours === ev.id) {   // 8g : jamais une fenetre qui attend un clic quand l'utilisateur est absent
          autorisationEnCours = null; $('confirmation-modal').classList.add('hidden');
          const c = $(`appel-${ev.id}`);
          if (c) c.textContent += T('ui.agent_v2.accord_demande_sur_telegram_la');
        }
        const t = taches.find((x) => x.id === ev.id);
        if (t) { t.detail = T('ui.agent_v2.en_attente_de_ton_accord'); }
        dessinerTaches(); break;
      }
      if (autorisationEnCours === ev.id) { autorisationEnCours = null; $('confirmation-modal').classList.add('hidden'); }
      const t = taches.find((x) => x.id === ev.id);
      const c = $(`appel-${ev.id}`);
      if (c) c.textContent += ev.perimee ? T('ui.agent_v2.pas_de_reponse_non_fait') : ev.accordee ? T('ui.agent_v2.autorise_par_toi') : T('ui.agent_v2.refuse_par_toi');
      if (t && !ev.accordee) { t.etat = 'annule'; t.detail = T('ui.agent_v2.refuse'); }
      dessinerTaches(); break;
    }
    case 'resultat_outil': {
      const t = taches.find((x) => x.id === ev.id);
      // 8q : l'etat du geste vient du programme (etats.py) : fait, raté, ou à vérifier
      if (t) {
        t.etat = { reussi: 'fait', echoue: 'bloque', a_confirmer: 'a-verifier' }[ev.etat] || 'fait';
        t.detail = `${{ reussi: T('ui.agent_v2.detail_fait'), echoue: T('ui.agent_v2.detail_rate'), a_confirmer: T('ui.agent_v2.detail_a_verifier') }[ev.etat] || T('ui.agent_v2.detail_fait')} · ${ev.duree} s`;
      }
      const c = $(`appel-${ev.id}`);
      if (c) c.textContent += `\n→ ${ev.resultat.slice(0, 600)}`;
      if (ev.serveur === 'memoire') chargerCarnet();
      if (ev.serveur === 'competences') chargerCompetences();
      if (ev.serveur === 'planificateur') chargerTaches();
      dessinerTaches(); defiler(); break;
    }
    case 'erreur': nouvelleLigne('response').textContent = `⚠ ${ev.texte}`; statutAgent(T('ui.agent_v2.erreur'), 'status-error'); badgeMission(T('ui.agent_v2.erreur'), 'erreur'); break;
    case 'guidage_pris': majGuidage(ev.ids, 'pris'); break;
    case 'guidage_suivant': majGuidage(ev.ids, 'suivant'); break;
    case 'guidage_jete': majGuidage(ev.ids, 'jete'); break;
    case 'fin_mission':
      missionGuidable = false;
      clearInterval(chrono);
      reinitialiserPause(false);
      if (autorisationEnCours) { autorisationEnCours = null; $('confirmation-modal').classList.add('hidden'); }
      if (questionEnCours) { fermerQuestion(questionEnCours); questionEnCours = null; }
      $('chat-input').placeholder = placeholderOrigine;
      // 8f : jamais « Terminée » quand des étapes restent à faire, ou quand l'utilisateur doit répondre à une question
      if (!$('mission-etat-badge').classList.contains('erreur')) {
        if (etatFinal === 'inachevee') badgeMission(T('ui.agent_v2.inachevee'), 'erreur');
        else if (etatFinal === 'attente') badgeMission(T('ui.agent_v2.en_attente_de_ta_reponse'), 'en-cours');
        else badgeMission(T('ui.agent_v2.terminee'), 'terminee');
      }
      statutAgent(T('ui.agent_v2.au_repos'), 'status-idle');
      $('chat-send').disabled = false;
      chargerHistorique();
      if (!ev.differee && !ev.file && document.hasFocus()) $('chat-input').focus(); break;
  }
}

function reinitialiserPause(possible) {
  const bouton = $('btn-mission-pause');
  bouton.disabled = !possible;
  bouton.textContent = T('ui.agent_v2.pause');
  $('mission-reprise').hidden = true;
  $('mission-consigne').value = '';
}

$('btn-mission-pause').addEventListener('click', async () => {
  const r = await api().mission_pause();
  if (!r.ok) nouvelleLigne('action').textContent = r.raison;
});

$('mission-reprise').addEventListener('submit', async (e) => {
  e.preventDefault();
  const r = await api().mission_reprendre($('mission-consigne').value);
  if (!r.ok) nouvelleLigne('action').textContent = r.raison;
});

// ---------- envoi d'un message ----------
// 9K. Les libellés de file sont neutres. La consigne reste dans le fil de la mission.
let versionFile = 0, depotFile = null;
const fileInfo = texte => { $('file-info').textContent = texte; };
function ouvrirFile(ouvrir) {
  const colonne = document.querySelector('.dashboard-mission');
  if (ouvrir && colonne.classList.contains('panneau-replie')) colonne.querySelector('.bouton-replier')?.click();
  $('file-liste').hidden = !ouvrir;
  $('file-ouvrir').setAttribute('aria-expanded', String(ouvrir));
}
$('file-ouvrir').onclick = () => ouvrirFile($('file-liste').hidden);
async function piloterFile(m, action) {
  try {
    const r = await api().file_commande(m.id, m.version, action);
    fileInfo(r.ok ? '' : r.raison);
    await actualiserFile();
  } catch { fileInfo(T('ui.agent_v2.commande_non_confirmee_verifie_la')); }
}
async function actualiserFile() {
  const version = ++versionFile;
  const r = await api().file_etat();
  if (version !== versionFile || !r.disponible) return;
  $('file-panel').hidden = $('ajouter-file').hidden = false;
  const liste = $('file-liste'), stop = $('file-stop');
  const fin = m => ['terminee','annulee','erreur'].includes(m.etat);
  const nombre = r.missions.filter(m => !fin(m)).length;
  $('file-ouvrir').textContent = (r.stop ? T('ui.agent_v2.en_pause') : T('ui.agent_v2.file')) + ' · ' + nombre;
  stop.textContent = r.stop ? T('ui.agent_v2.reprendre_la_file') : T('ui.agent_v2.geler_les_departs');
  stop.onclick = () => piloterFile({id: 0, version: 0}, r.stop ? 'continuer' : 'bloquer');
  $('file-panel').classList.toggle('file-gelee', r.stop);
  const contenu = document.createDocumentFragment();
  if (!r.missions.length) contenu.append(T('ui.agent_v2.aucune_demande'));
  for (const m of r.missions) {
    const ligne = document.createElement('article');
    ligne.className = 'file-ligne ' + m.etat;
    const titre = document.createElement('strong');
    titre.textContent = '#' + m.id + ' · ' + m.origine + ' · ' + m.libelle;
    const detail = document.createElement('small');
    detail.textContent = [new Date(1000*m.cree).toLocaleString(LANGUE, {day:'2-digit', month:'2-digit',
      hour:'2-digit',minute:'2-digit'}), m.bilan, m.motif, m.priorite > 0 ? T('ui.agent_v2.prioritaire') : ''].filter(Boolean).join(' · ');
    ligne.append(titre, detail);
    const bouton = (libelle, action) => {
      const b = document.createElement('button');
      b.className = 'file-btn'; b.type = 'button'; b.textContent = libelle;
      b.onclick = async () => { b.disabled = true; await piloterFile(m, action); b.disabled = false; };
      ligne.append(b);
    };
    if (m.etat === 'prete') bouton(T('ui.agent_v2.en_premier'), 'premier');
    if (['prete','active'].includes(m.etat)) bouton(T('ui.agent_v2.suspendre'), 'suspendre');
    if (m.etat === 'ecran') bouton(T('ui.agent_v2.donner_la_main'), 'ecran');
    if (['suspendue','interrompue','moteur','ressource'].includes(m.etat)) bouton(T('ui.agent_v2.reprendre'),'reprendre');
    if (!fin(m) && !['cloture','suspension'].includes(m.etat)) bouton(T('ui.agent_v2.annuler'),'annuler');
    if (fin(m) && m.conversation) {
      const voir = document.createElement('button');
      voir.className = 'file-btn'; voir.type = 'button'; voir.textContent = T('ui.agent_v2.voir_le_fil');
      voir.onclick = async () => {
        const rep = await api().conversation_reprendre(m.conversation);
        if (rep.ok) afficherConversation(rep.messages); else fileInfo(rep.raison);
      };
      ligne.append(voir);
    }
    contenu.append(ligne);
  }
  liste.replaceChildren(contenu);
}
$('ajouter-file').onclick = async () => {
  const b = $('ajouter-file'), zone = $('chat-input'), texte = zone.value.trim(), pj = pieceJointe;
  if (b.disabled || (!texte && !pj)) return;
  b.disabled = true;
  try {
    if (!depotFile || depotFile.texte !== texte || depotFile.pj !== pj)
      depotFile = {texte, pj, cle: crypto.randomUUID()};
    const r = await api().file_ajouter(texte, depotFile.cle, pj);
    if (!r.ok) { fileInfo(r.raison); return; }
    if (zone.value.trim() === texte) zone.value = '';
    if (pieceJointe === pj) retirerPieceJointe();
    depotFile = null;
    fileInfo('Demande #' + r.id + T('ui.agent_v2.enregistree'));
    ouvrirFile(true);
    await actualiserFile();
  } catch { fileInfo(T('ui.agent_v2.verifie_la_file_avant_de')); }
  finally { b.disabled = false; }
};

async function envoyer() {
  agentCourant = 'chef';
  // une nouvelle demande ramene le flux au direct
  const zoneChef = contenu(); zoneChef.dataset.suivre = '1';
  const retour = zoneChef.parentElement.querySelector(':scope > button'); if (retour) retour.style.display = 'none';
  const zone = $('chat-input');
  let texte = zone.value.trim();
  if (!texte && !pieceJointe) return;
  if (pieceJointe) {
    // le trombone : la fenetre depose le fichier dans Documents\Pieces jointes et donne son chemin au chef
    const j = await api().joindre_fichier(pieceJointe.nom, pieceJointe.contenu);
    if (!j.ok) { nouvelleLigne('response').textContent = `⚠ ${j.raison}`; defiler(); return; }
    texte = `${T('ui.agent_v2.v1_n_n_piece_jointe', {v1: texte || T('ui.agent_v2.voici_piece_jointe'), v2: j.chemin})}`;
  }
  const r = await api().envoyer(texte);
  agentCourant = 'chef';   // des evenements ont pu arriver pendant l'attente
  if (!r.ok) { nouvelleLigne('response').textContent = `⚠ ${r.raison}`; return; }
  zone.value = '';
  // « Je m'absente » : le bandeau le montre ; « Fais ton exploration complete » : l'avancement arrive par evenements
  if (r.absent || r.commande) { retirerPieceJointe(); return; }
  retirerPieceJointe();
  const c = nouvelleLigne('response');
  c.style.opacity = '0.75';
  if (r.guidage) {   // guidage pendant la mission (27/11/2026) : lu au prochain moment sur, sans annuler la mission
    c.dataset.guidage = r.guidage;
    c.dataset.texte = texte;
    etatGuidage(c, r.etat === 'suivante' ? 'suivant' : r.apres_accord ? 'accord' : 'attente');
  } else {
    $('chat-send').disabled = true;
    c.textContent = `🧑 ${texte}`;
  }
  defiler();
}
const ETATS_GUIDAGE = {
  attente: T('ui.agent_v2.en_attente_2'), accord: T('ui.agent_v2.lu_apres_ta_reponse_a'), pris: T('ui.agent_v2.pris_en_compte'),
  suivant: T('ui.agent_v2.devient_la_demande_suivante'), jete: T('ui.agent_v2.non_pris_en_compte_mission'),
};
function etatGuidage(ligne, etat) { ligne.textContent = `🧑 ${ligne.dataset.texte} · ${ETATS_GUIDAGE[etat]}`; }
function majGuidage(ids, etat) {
  ids.forEach((id) => {
    const ligne = document.querySelector(`[data-guidage="${id}"]`);
    if (ligne) etatGuidage(ligne, etat);
  });
}
$('chat-send').addEventListener('click', envoyer);
$('chat-input').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); envoyer(); } });

// ---------- le trombone : choisir une piece jointe, la previsualiser, la retirer ----------
let pieceJointe = null;   // { nom, contenu (data URL) }
function retirerPieceJointe() {
  pieceJointe = null;
  $('file-input').value = '';
  $('file-preview-container').classList.add('hidden');
  $('file-preview-image').classList.add('hidden');
}
$('file-input').addEventListener('change', () => {
  const fichier = $('file-input').files[0];
  if (!fichier) return;
  const lecteur = new FileReader();
  lecteur.onload = () => {
    pieceJointe = { nom: fichier.name, contenu: lecteur.result };
    $('file-preview-name').textContent = fichier.name;
    $('file-preview-size').textContent = `${(fichier.size / 1024).toFixed(0)} Ko`;
    const image = fichier.type.startsWith('image/');
    $('file-preview-image').classList.toggle('hidden', !image);
    if (image) $('file-preview-image').src = lecteur.result;
    $('file-preview-container').classList.remove('hidden');
    $('chat-input').focus();
  };
  lecteur.readAsDataURL(fichier);
});
$('file-preview-remove').addEventListener('click', retirerPieceJointe);

// ---------- ecoute : la dictee Whisper (Ctrl gauche + Alt gauche) colle le texte dans la zone de saisie ----------
let modeConversation = false;
function preparerConversation() {
  const rangee = document.querySelector('#chat-buttons .chat-buttons-row');
  const bouton = document.createElement('button');
  bouton.id = 'mode-conversation';
  bouton.className = 'file-button';
  bouton.title = T('ui.agent_v2.mode_conversation_ce_que_tu');
  bouton.innerHTML = '<i class="fas fa-microphone"></i>';
  bouton.addEventListener('click', () => {
    modeConversation = !modeConversation;
    bouton.style.color = modeConversation ? '#00ffaa' : '';
    bouton.style.textShadow = modeConversation ? '0 0 8px #00ffaa' : '';
    $('chat-input').placeholder = modeConversation
      ? T('ui.agent_v2.mode_conversation_maintiens_ctrl_alt')
      : T('ui.agent_v2.ecrire_un_message_a_l');
    $('chat-input').focus();
  });
  rangee.prepend(bouton);
}
// ---------- nouvelle conversation : repartir sur un fil neuf (le carnet et les competences restent) ----------
function preparerNouvelleConversation() {
  const bouton = document.createElement('button');
  bouton.id = 'nouvelle-conversation';
  bouton.className = 'file-button';
  bouton.title = T('ui.agent_v2.nouvelle_conversation_repartir_de_zero');
  // libelle visible (L'utilisateur, 28/11/2026 : le « + » seul n'etait pas reconnu comme « nouvelle conversation »)
  bouton.innerHTML = `<i class="fas fa-plus"></i><span>${T('ui.agent_v2.nouvelle_conversation')}</span>`;
  Object.assign(bouton.style, { width: 'auto', padding: '0 10px', gap: '6px', fontSize: '13px', whiteSpace: 'nowrap' });
  bouton.addEventListener('click', async () => {
    const r = await api().nouvelle_conversation();
    if (!r.ok) { nouvelleLigne('response').textContent = `⚠ ${r.raison}`; defiler(); return; }
    agentCourant = 'chef';
    preparerColonne();
    Object.keys(celluleEnCours).forEach((k) => delete celluleEnCours[k]);
    majJaugeMemoire(0, 0);
    nouvelleLigne('response').textContent = T('ui.agent_v2.nouvelle_conversation_le_carnet_et');
    setTimeout(chargerHistorique, 300);   // le noyau bascule de fil juste apres la reponse
    $('chat-input').focus();
  });
  document.querySelector('#chat-buttons .chat-buttons-row').prepend(bouton);
}
// La dictee colle son texte : en mode conversation, on l'envoie aussitot.
$('chat-input').addEventListener('paste', () => {
  if (modeConversation) setTimeout(() => { if (!$('chat-send').disabled) envoyer(); }, 80);
});
// Appuyer sur Ctrl + Alt pour parler coupe la parole a l'agent.
document.addEventListener('keydown', (e) => {
  if ((e.key === 'Control' && e.altKey) || (e.key === 'Alt' && e.ctrlKey)) couperVoix();
});
// La zone de saisie reste prete a recevoir la dictee.
window.addEventListener('focus', () => $('chat-input').focus());
document.addEventListener('click', (e) => {
  // Pas de retour dans la zone de saisie si l'utilisateur vient de surligner du texte (sinon la selection s'efface) - 11/11/2026
  if (String(window.getSelection())) return;
  if (!e.target.closest('input, textarea, select, button, a, label, .modal-content, #panneau-artefact')) $('chat-input').focus();
});
$('emergency-stop-btn').addEventListener('click', () => { couperVoix(); api().arreter(); });
$('btn-mission-annuler').addEventListener('click', () => { couperVoix(); api().arreter(); });

// ---------- « Je m'absente » et « Toujours pour ce geste » (29/11/2026) ----------
// Absent, niveau Autonome : la mission en cours ou la suivante ne demande plus rien, sauf l'envoi d'un mail et les actions
// risquees apres un contenu exterieur (sur Telegram). Niveaux Prudent et Equilibre : chaque accord part sur Telegram et la
// mission continue sans l'attendre (19/12/2026). Jusqu'a la fin de la mission ou « Je suis la ».
let absentDOffice = false;
function preparerAbsent(actif, dOffice) {
  absentDOffice = dOffice === true;
  const bouton = document.createElement('button');
  bouton.id = 'btn-absent';
  bouton.className = 'mission-btn';
  bouton.addEventListener('click', () => (bouton.dataset.actif === '1' ? api().je_suis_la() : api().je_m_absente()));
  document.querySelector('.mission-controles').prepend(bouton);
  const bandeau = document.createElement('div');
  bandeau.id = 'bandeau-absent';
  bandeau.hidden = true;
  bandeau.style.cssText = 'position:fixed;top:8px;left:50%;transform:translateX(-50%);z-index:2000;background:#7a4b00;'
    + 'color:#fff;padding:8px 14px;border-radius:8px;box-shadow:0 2px 10px rgba(0,0,0,.4);max-width:90vw;font-size:14px';
  bandeau.innerHTML = `🚶 <strong>${T('ui.agent_v2.mode_absent')}</strong> : ` + (absentDOffice
    ? T('ui.agent_v2.je_ne_te_demande_rien')
    : T('ui.agent_v2.chaque_accord_t_attend_sur'))
    + ` <button class="mission-btn" id="btn-je-suis-la" style="margin-left:8px">${T('ui.agent_v2.je_suis_la')}</button>`;
  document.body.appendChild(bandeau);
  $('btn-je-suis-la').addEventListener('click', () => api().je_suis_la());
  montrerAbsent(actif);
}
function montrerAbsent(actif) {
  const bouton = $('btn-absent');
  if (!bouton) return;
  bouton.dataset.actif = actif ? '1' : '0';
  bouton.innerHTML = actif ? `<i class="fas fa-user-check"></i> ${T('ui.agent_v2.je_suis_la')}` : `<i class="fas fa-walking"></i> ${T('ui.agent_v2.je_m_absente')}`;
  bouton.title = actif ? T('ui.agent_v2.revenir_les_demandes_d_accord')
    : absentDOffice ? T('ui.agent_v2.la_mission_en_cours_ou')
      : T('ui.agent_v2.la_mission_en_cours_ou_2');
  $('bandeau-absent').hidden = !actif;
}
function preparerVoletAccords() {
  const volet = document.createElement('div');
  volet.className = 'right-accordion memory-explorer-accordion';
  volet.innerHTML = `
    <div class="accordion-header memory-header connected" data-target="accords-list">
      <span class="memory-label"><i class="fas fa-infinity"></i> ${T('ui.agent_v2.accords_permanents')}</span><span class="triangle">▶</span>
    </div>
    <div id="accords-list" class="accordion-content">
      <div id="accords-arbre" class="memory-tree" style="max-height:300px;overflow-y:auto"></div>
    </div>`;
  $('right-panel').appendChild(volet);
  const entete = volet.querySelector('.accordion-header');
  entete.addEventListener('click', () => { $('accords-list').classList.toggle('open'); entete.classList.toggle('open'); });
}
async function chargerAccords() {
  const liste = await api().accords_lister();
  $('accords-arbre').innerHTML = liste.length ? liste.map((a) => `
    <div class="memory-doc"><small>${echapper(dateLisible(a.quand))}</small><br>${echapper(a.libelle)}<br>
      <button class="mission-btn" style="margin-top:4px" data-accord="${a.id}">${T('ui.agent_v2.retirer')}</button></div>`).join('')
    : `<div class="memory-empty">${T('ui.agent_v2.aucun_accord_permanent_le_bouton')}</div>`;
  $('accords-arbre').querySelectorAll('[data-accord]').forEach((b) => b.addEventListener('click', async () => {
    await api().accords_retirer(b.dataset.accord);
    nouvelleLigne('action').textContent = T('ui.agent_v2.accord_permanent_retire_ce_geste');
    defiler();
    chargerAccords();
  }));
}

// ---------- la marche arriere (filet de securite du 12/11/2026 ; accord de l'utilisateur du 29/11/2026) ----------
// Les points de retour, du plus recent au plus ancien ; un clic montre en une phrase ce qui va revenir en arriere,
// puis un seul clic confirme. Un fichier modifie depuis (par l'utilisateur) n'est remis que s'il le choisit.
function preparerMarcheArriere() {
  const fenetre = document.createElement('div');
  fenetre.id = 'marche-arriere';
  fenetre.className = 'modal-overlay hidden';
  fenetre.innerHTML = `<div class="modal-content modal-info">
    <div class="modal-header"><h3>${T('ui.agent_v2.marche_arriere')}</h3>
      <button class="modal-close" id="ma-fermer"><i class="fas fa-times"></i></button></div>
    <div class="modal-body" id="ma-corps" style="max-height:60vh;overflow-y:auto"></div>
    <div class="modal-footer" id="ma-pied"></div></div>`;
  document.body.appendChild(fenetre);
  const corps = $('ma-corps'), pied = $('ma-pied');
  const fermer = () => fenetre.classList.add('hidden');
  $('ma-fermer').addEventListener('click', fermer);

  async function lister() {
    pied.innerHTML = '';
    const points = await api().points_de_retour();
    if (!points.length) { corps.textContent = T('ui.agent_v2.aucun_point_de_retour_rien'); return; }
    corps.innerHTML = points.map((p) => `<div style="margin-bottom:14px">
      <button class="mission-btn" data-point="${echapper(p.point)}">↶ ${echapper(p.libelle)}</button>
      ${p.tours.map((t) => `<div style="margin:4px 0 0 18px">
        <a href="#" data-point="${echapper(t.point)}" title="${T('ui.agent_v2.revenir_a_l_etat_d', {v1: echapper(t.libelle)})}">↶ ${echapper(t.libelle)}</a> :
        ${echapper(t.lignes.join(' ; ') || T('ui.agent_v2.aucun_changement_de_fichier_constate'))}</div>`).join('')}
      ${p.non_defaisable.length ? `<div style="margin:4px 0 0 18px">${T('ui.agent_v2.non_defaisable_v1', {v1: echapper(p.non_defaisable.join(' ; '))})}</div>` : ''}
    </div>`).join('');
    corps.querySelectorAll('[data-point]').forEach((el) => el.addEventListener('click', (ev) => {
      ev.preventDefault(); apercu(el.dataset.point);
    }));
  }

  async function apercu(point) {
    const a = await api().apercu_retour(point);
    if (!a) { lister(); return; }
    corps.innerHTML = `<p><strong>${echapper(a.phrase)}</strong></p>` + (a.modifies.length
      ? `<p>${T('ui.agent_v2.modifie_depuis_par_toi_je')}</p>`
        + a.modifies.map((c, i) => `<div style="margin:4px 0">${echapper(c)}<br>
          <label><input type="radio" name="ma-${i}" value="garder" checked> ${T('ui.agent_v2.garder_ma_version')}</label>
          <label style="margin-left:12px"><input type="radio" name="ma-${i}" value="remettre" data-chemin="${echapper(c)}"> ${T('ui.agent_v2.remettre_quand_meme')}</label></div>`).join('')
      : '');
    pied.innerHTML = `<button class="btn-modal btn-danger" id="ma-retour">${T('ui.agent_v2.retour_a_la_liste')}</button>
      <button class="btn-modal btn-success" id="ma-confirmer">↶ Confirmer</button>`;
    $('ma-retour').addEventListener('click', lister);
    $('ma-confirmer').addEventListener('click', async () => {
      const remettre = [...corps.querySelectorAll('input[value="remettre"]:checked')].map((x) => x.dataset.chemin);
      const r = await api().revenir(point, remettre);
      fermer();
      agentCourant = 'chef';
      nouvelleLigne(r.ok ? 'action' : 'response').textContent = `${r.ok ? '↶' : '⚠'} ${r.texte}`;
      defiler();
    });
  }

  const bouton = document.createElement('button');
  bouton.id = 'btn-marche-arriere';
  bouton.className = 'mission-btn';
  bouton.title = T('ui.agent_v2.remettre_les_fichiers_comme_avant');
  bouton.innerHTML = `<i class="fas fa-undo"></i> ${T('ui.agent_v2.marche_arriere_2')}`;
  bouton.addEventListener('click', () => { fenetre.classList.remove('hidden'); corps.textContent = '…'; lister(); });
  document.querySelector('.mission-controles').prepend(bouton);
}

// ---------- au demarrage : agent et MCP reels ----------
// ---------- les serveurs MCP branches (au demarrage, ou quand le branchement finit apres la fenetre) ----------
let enBranchement = false, outilsRecus = null;   // outilsRecus : evenement arrive avant l'etape qui l'affiche
function dessinerOutils(serveurs) {
  $('mcp-status-list').innerHTML = serveurs.map((s) => {
    const ok = s.etat === 'branche';
    const auto = s.outils.filter((o) => o.niveau === 'auto').length;
    return `<div class="mcp-item ${ok ? 'status-ready' : 'status-error'}" title="${echapper(s.etat)}">
      <span class="mcp-indicator"></span><span class="mcp-name">${echapper(s.nom)} · ${s.outils.length} outils (${auto} libres)</span></div>`;
  }).join('') || `<div class="mcp-item status-error"><span class="mcp-indicator"></span><span class="mcp-name">${T('ui.agent_v2.aucun_mcp')}</span></div>`;
  $('mcp-status-list').classList.add('open');
  nouvelleLigne('response').textContent = `${T('ui.agent_v2.agent_local_pret_v1_mcp', {v1: serveurs.length})}`;
}
function outilsBranches(ev) {
  if (!enBranchement) { outilsRecus = ev; return; }
  enBranchement = false;
  agentCourant = 'chef';
  dessinerOutils(ev.serveurs || []);
  const statut = document.querySelector('#agents-list [data-agent="chef"] .agent-status');
  if (statut && statut.textContent === T('ui.page.demarrage')) statut.textContent = T('ui.agent_v2.au_repos');
  defiler();
}

// Chaque etape est independante (12/12/2026) : une etape ratee (service de voix, Telegram…) est notee dans la console
// et n'empeche plus les suivantes (jauges, volets) de se mettre en place.
async function etapeDuDemarrage(nom, faire) {
  try { await faire(); } catch (err) { console.error(`${T('ui.agent_v2.demarrage_de_la_fenetre_v1', {v1: nom})}`, err); }
}
window.addEventListener('pywebviewready', async () => {
  await etapeDuDemarrage('colonne', preparerColonne);
  let e = { serveurs: [] };
  await etapeDuDemarrage(T('ui.agent_v2.etat'), async () => { e = await api().etat(); });
  await etapeDuDemarrage(T('ui.agent_v2.file_des_missions'), actualiserFile);
  const etiquette = document.querySelector('label[for="audio-output-mode"]');
  if (etiquette) etiquette.textContent = T('ui.agent_v2.voix');
  await etapeDuDemarrage('voix', preparerSelecteurVoix);
  await etapeDuDemarrage(T('ui.agent_v2.jauge_de_memoire'), preparerJaugeMemoire);
  await etapeDuDemarrage(T('ui.agent_v2.jauge_de_chauffe'), preparerJaugeChauffe);
  if (e.moteurs_installes?.ninfer && e.moteurs_installes?.llama) {   // 1.1.0 : seulement avec les deux moteurs
    await etapeDuDemarrage('moteur', () => preparerSelecteurMoteur(e.moteur));
  }
  await etapeDuDemarrage('conversation', preparerConversation);
  await etapeDuDemarrage(T('ui.agent_v2.agents_et_mcp'), () => {
    if (!e.pret && outilsRecus) Object.assign(e, { pret: true, serveurs: outilsRecus.serveurs || [] });
    $('agents-list').innerHTML = `<div class="agent-item" data-agent="chef">
    <span class="agent-name">${echapper(nomDuChef(e.moteur))}</span><span class="agent-status status-idle">${e.pret ? T('ui.agent_v2.au_repos') : T('ui.page.demarrage')}</span></div>`;
    if (e.pret) dessinerOutils(e.serveurs);
    else {   // le branchement continue (Internet coupe…) : le vrai nombre arrive par « outils_branches »
      enBranchement = true;
      nouvelleLigne('response').textContent = T('ui.agent_v2.agent_local_demarre_outils_en');
    }
    if (e.preparation) afficherPreparation(e.preparation);   // sinon, il arrive par l'evenement « preparation »
    defiler();
  });
  for (const [nom, faire] of [
    [T('ui.agent_v2.nouvelle_conversation_2'), preparerNouvelleConversation], ['carnet', chargerCarnet],
    [T('ui.agent_v2.volet_des_fiches'), preparerVoletCompetences], ['fiches', chargerCompetences],
    [T('ui.agent_v2.volet_des_lecons'), preparerVoletLecons], [T('ui.agent_v2.lecons'), chargerLecons],
    [T('ui.agent_v2.volet_des_accords'), preparerVoletAccords], ['accords', chargerAccords],
    [T('ui.agent_v2.volet_de_l_historique'), preparerVoletHistorique], ['historique', chargerHistorique],
    [T('ui.agent_v2.volet_des_taches'), preparerVoletTaches], [T('ui.agent_v2.taches'), chargerTaches],
    [T('ui.agent_v2.marche_arriere_3'), preparerMarcheArriere], ['absent', () => preparerAbsent(e.absent, e.absent_d_office)], ['reprise', proposerReprise],
  ]) await etapeDuDemarrage(nom, faire);
  await etapeDuDemarrage(T('ui.agent_v2.telegram'), async () => {
    const tg = await api().telegram_etat();   // Telegram : code d'appairage tant qu'aucun telephone n'est relie
    if (tg.actif && tg.code) {
      nouvelleLigne('action').textContent = `${T('ui.agent_v2.telegram_envoie_ce_code_a', {v1: tg.code})}`;
      defiler();
    }
  });
  setInterval(chargerTaches, 60000);
  setInterval(surveillerVeille, 30000);
});


// ---------- volet Memoire : le carnet ----------
function dessinerSouvenirs(liste) {
  const parCat = {};
  liste.forEach((s) => (parCat[s.categorie] ||= []).push(s));
  $('memory-stats-bar').innerHTML = `<span class="memory-total">${T('ui.agent_v2.v1_souvenir_s_v2_categorie', {v1: liste.length, v2: Object.keys(parCat).length})}</span>`;
  $('memory-tree').innerHTML = liste.length ? Object.entries(parCat).map(([cat, items]) => `
    <div class="memory-folder expanded">
      <div class="memory-folder-header"><i class="fas fa-folder-open"></i> ${echapper(cat)} (${items.length})</div>
      <div class="memory-folder-content" style="display:block">
        ${items.map((s) => `<div class="memory-doc" title="${T('ui.agent_v2.note_le_v1', {v1: echapper(s.cree)})}">${s.essentiel ? '★ ' : ''}[${s.id}] ${echapper(s.texte)}</div>`).join('')}
      </div></div>`).join('')
    : `<div class="memory-empty">${T('ui.agent_v2.carnet_vide_pour_l_instant')}</div>`;
}
async function chargerCarnet() {
  dessinerSouvenirs(await api().memoire_lister());
  document.querySelector('.memory-header')?.classList.add('connected');
}
async function chercherCarnet() {
  const q = $('memory-search-input').value.trim();
  const zone = $('memory-search-results');
  if (!q) { zone.classList.add('hidden'); return; }
  const res = await api().memoire_rechercher(q);
  zone.innerHTML = `<div class="memory-search-header">${T('ui.agent_v2.v1_resultat_s_pour_v2', {v1: res.length, v2: echapper(q)})}</div>` +
    res.map((s) => `<div class="memory-search-result">[${s.id}] (${echapper(s.categorie)}) ${echapper(s.texte)}</div>`).join('');
  zone.classList.remove('hidden');
}
$('memory-search-btn').addEventListener('click', chercherCarnet);
$('memory-search-input').addEventListener('keydown', (e) => { if (e.key === 'Enter') chercherCarnet(); });

// ---------- volet Competences : les fiches de savoir-faire ----------
function preparerVoletCompetences() {
  const volet = document.createElement('div');
  volet.className = T('ui.agent_v2.right_accordion_memory_explorer_accordion');
  volet.innerHTML = `
    <div class="accordion-header memory-header connected open" data-target="competences-list">
      <span class="memory-label"><i class="fas fa-book"></i> ${T('ui.agent_v2.competences')}</span><span class="triangle">▶</span>
    </div>
    <div id="competences-list" class="accordion-content open">
      <div id="competences-stats" class="memory-stats-bar"></div>
      <div id="competences-arbre" class="memory-tree"></div>
      <div id="competence-apercu" class="memory-preview hidden" style="white-space:pre-wrap"></div>
      <div id="competence-procedure"></div>
    </div>`;
  $('right-panel').appendChild(volet);
  const entete = volet.querySelector('.accordion-header');
  entete.addEventListener('click', () => { $('competences-list').classList.toggle('open'); entete.classList.toggle('open'); });
}
async function chargerCompetences() {
  const liste = await api().competences_lister();
  $('competences-stats').innerHTML = `<span class="memory-total">${T('ui.agent_v2.v1_competence_s', {v1: liste.length})}</span>`;
  $('competences-arbre').innerHTML = liste.length ? liste.map((c) => `
    <div class="memory-doc" data-competence="${echapper(c.nom)}" title="${T('ui.agent_v2.mise_a_jour_le_v1', {v1: echapper(c.maj)})}">
      📘 <strong>${echapper(c.nom)}</strong><br><small>${echapper(c.description)}</small></div>`).join('')
    : `<div class="memory-empty">${T('ui.agent_v2.aucune_competence_pour_l_instant')}</div>`;
  $('competences-arbre').querySelectorAll('[data-competence]').forEach((el) =>
    el.addEventListener('click', () => ouvrirCompetence(el.dataset.competence)));
}

async function ouvrirCompetence(nom) {
  competenceChoisie = nom;
  const f = await api().competence_lire(nom);
  if (competenceChoisie !== nom) return;
  ficheAffichee = f;
  const apercu = $('competence-apercu');
  apercu.textContent = f ? `${f.nom}\n${f.description}\n\n${f.contenu}` : T('ui.agent_v2.fiche_introuvable');
  apercu.classList.remove('hidden');
  afficherProcedure();
}

function afficherProcedure() {
  const zone = $('competence-procedure');
  if (!zone) return;
  zone.replaceChildren();
  const fiche = ficheAffichee;
  if (!fiche) return;
  zone.className = 'procedure-commande';
  const proposition = propositionProcedure?.nom === fiche.nom ? propositionProcedure : null;
  const etat = document.createElement('span');
  etat.setAttribute('role', 'status');
  etat.textContent = fiche.erreur_procedure || '';
  zone.appendChild(etat);

  function bouton(texte, action) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'mission-btn mission-btn-reprendre';
    b.textContent = texte;
    b.addEventListener('click', async () => {
      b.disabled = true;
      try {
        const r = await action();
        if (r?.ok === false) etat.textContent = r.raison;
      } finally {
        b.disabled = false;
      }
    });
    zone.appendChild(b);
  }

  bouton(fiche.procedure || proposition ? T('ui.agent_v2.proposer_une_autre_procedure') : T('ui.agent_v2.proposer_une_procedure'), async () => {
    const r = await api().procedure_proposer(fiche.nom);
    if (r.ok) etat.textContent = T('ui.agent_v2.le_modele_prepare_une_proposition');
    return r;
  });
  const definition = proposition?.definition || fiche.procedure;
  if (!definition) return;
  const titre = document.createElement('strong');
  titre.textContent = proposition ? T('ui.agent_v2.procedure_proposee') : T('ui.agent_v2.procedure_enregistree');
  zone.appendChild(titre);
  if (definition.demande) {   // 9F : la phrase-motif validee par l'utilisateur (la procedure se lance seule)
    const quand = document.createElement('p');
    quand.textContent = `${T('ui.agent_v2.se_lance_seule_quand_la', {v1: definition.demande})}`
      + (definition.sauf ? ` (sauf : ${definition.sauf})` : '');
    zone.appendChild(quand);
  }
  const liste = document.createElement('ol');
  for (const etape of definition.etapes) {
    const li = document.createElement('li');
    const details = document.createElement('pre');
    li.textContent = etape.titre;
    details.textContent = `${etape.outil}\n${JSON.stringify(etape.arguments)}`;
    li.appendChild(details);
    liste.appendChild(li);
  }
  zone.appendChild(liste);
  if (proposition) {
    const valeurs = document.createElement('pre');
    valeurs.textContent = Object.entries(definition.parametres)
      .map(([nom, defaut]) => `${nom} = ${JSON.stringify(defaut)}`).join('\n');
    if (valeurs.textContent) zone.appendChild(valeurs);
    bouton(T('ui.agent_v2.enregistrer_cette_procedure'), async () => {
      const r = await api().procedure_enregistrer(proposition.id);
      if (r.ok) {
        propositionProcedure = null;
        if (competenceChoisie === fiche.nom) await ouvrirCompetence(fiche.nom);
      }
      return r;
    });
    return;
  }
  const champs = Object.entries(definition.parametres).map(([nom, defaut]) => {
    const label = document.createElement('label');
    label.textContent = nom.replaceAll('_', ' ');
    const champ = document.createElement('input');
    champ.type = typeof defaut === 'number' ? 'number' : typeof defaut === 'boolean' ? 'checkbox' : 'text';
    champ.className = 'mission-input';
    champ.value = defaut;
    if (champ.type === 'checkbox') champ.checked = defaut;
    if (champ.type === 'number') champ.step = Number.isInteger(defaut) ? '1' : 'any';
    label.appendChild(champ);
    zone.appendChild(label);
    return [nom, champ];
  });
  bouton(T('ui.agent_v2.executer_la_procedure'), () => {
    if (champs.some(([, champ]) => champ.type === 'number' && (!champ.value || !champ.checkValidity()))) {
      return {ok: false, raison: T('ui.agent_v2.verifie_les_parametres_numeriques')};
    }
    const valeurs = Object.fromEntries(champs.map(([nom, champ]) => [nom,
      champ.type === 'checkbox' ? champ.checked : champ.type === 'number' ? champ.valueAsNumber : champ.value]));
    return api().procedure_executer(fiche.nom, valeurs);
  });
}

// ---------- relecture de fin de mission et volet « Ce que j'ai appris » (27/11/2026) ----------
// La relecture tourne en arriere-plan, agent libre : elle ne change pas l'etat affiche de l'agent.
function afficherRelecture(ev) {
  let texte;
  if (ev.etat === 'debut') texte = T('ui.agent_v2.relecture_de_la_mission_en');
  else if (ev.etat === 'abandon') texte = T('ui.agent_v2.relecture_abandonnee_ta_nouvelle_demande');
  else if (ev.etat === 'erreur') texte = `${T('ui.agent_v2.relecture_interrompue_v1', {v1: ev.texte})}`;
  else {
    const ecrites = (ev.lecons || []).filter((l) => l.ecrit);
    const ecartees = (ev.lecons || []).length - ecrites.length;
    texte = ecrites.length ? '📘 Retenu :\n' + ecrites.map((l) => `• ${l.texte}`).join('\n') : T('ui.agent_v2.relecture_rien_de_nouveau_a');
    if (ecartees) texte += `${T('ui.agent_v2.n_v1_proposition_s_ecartee', {v1: ecartees})}`;
  }
  nouvelleLigne('action').textContent = texte;
  defiler();
}
// Le reve : temps calme, agent libre ; une demande de l'utilisateur l'arrete net.
function afficherReve(ev) {
  let texte;
  if (ev.etat === 'debut') texte = T('ui.agent_v2.reve_je_range_ma_memoire');
  else if (ev.etat === 'abandon') texte = T('ui.agent_v2.reve_interrompu_ta_demande_passe');
  else if (ev.etat === 'erreur') texte = `${T('ui.agent_v2.reve_arrete_v1', {v1: ev.texte})}`;
  else if (ev.etat === 'rien') texte = ev.texte;   // pas de reve : la raison, une fois par temps calme (29/11/2026)
  else {
    const b = ev.bilan || {};
    const ch = b.changements || [];
    texte = `${T('ui.agent_v2.reve_v1_v2_conversation_s', {v1: b.termine ? T('ui.agent_v2.termine') : T('ui.agent_v2.mis_en_pause_duree_maximale'), v2: b.notes || 0})} `
      + (ch.length ? `${ch.length} changement(s) :\n` + ch.map((c) => `• ${c}`).join('\n') : T('ui.agent_v2.rien_a_changer'))
      + (b.signalements ? `${T('ui.agent_v2.n_v1_point_s_a', {v1: b.signalements})}` : '')
      + (b.propositions ? `${T('ui.agent_v2.n_v1_proposition_s_d', {v1: b.propositions})}` : '');
  }
  nouvelleLigne('action').textContent = texte;
  defiler();
}
// L'exploration du terrain : temps calme, lecture seule ; une demande de l'utilisateur l'arrete net.
let ligneAvancement = null;   // exploration complete : une seule ligne, remplacee a chaque terrain (29/11/2026)
function afficherExploration(ev) {
  let texte;
  if (ev.etat === 'avancement') {
    if (!ligneAvancement) ligneAvancement = nouvelleLigne('action');
    ligneAvancement.textContent = `${T('ui.agent_v2.exploration_complete_terrain_v1_sur', {v1: ev.numero, v2: ev.total, v3: ev.nom})}`;
    defiler(); return;
  }
  ligneAvancement = null;
  if (ev.etat === 'debut' && ev.complete) texte = `${T('ui.agent_v2.exploration_complete_v1_terrain_s', {v1: ev.total})}`;
  else if (ev.etat === 'fin' && ev.complete) {
    const n = ev.notes || [];
    texte = T('ui.agent_v2.exploration_complete_bilan', {etat: ev.restants ? T('ui.agent_v2.exploration_interrompue') : T('ui.agent_v2.exploration_terminee'), duree: ev.duree ? (ev.duree < 90 ? T('ui.agent_v2.en_secondes', {n: ev.duree}) : T('ui.agent_v2.en_minutes', {n: Math.round(ev.duree / 60)})) : ''})
      + `${T('ui.agent_v2.v1_note_s_ecrite_s', {v1: n.length, v2: ev.ecartees || 0})}`
      + (ev.restants ? `${T('ui.agent_v2.v1_terrain_s_restant_s', {v1: ev.restants})}` : '.');
  }
  else if (ev.etat === 'debut') texte = T('ui.agent_v2.exploration_je_decouvre_ton_ordinateur');
  else if (ev.etat === 'abandon') texte = T('ui.agent_v2.exploration_interrompue_ta_demande_passe');
  else if (ev.etat === 'erreur') texte = `${T('ui.agent_v2.exploration_arretee_v1', {v1: ev.texte})}`;
  else {
    const n = ev.notes || [];
    texte = n.length ? `${T('ui.agent_v2.exploration_v1_note_s_gardee', {v1: n.length})}` + n.map((x) => `• ${x}`).join('\n')
      : T('ui.agent_v2.exploration_rien_de_nouveau_a');
  }
  nouvelleLigne('action').textContent = texte;
  defiler();
}
// Le controle de preparation au demarrage : une seule ligne, qu'elle arrive avec
// l'etat de depart ou plus tard par un evenement.
let preparationAffichee = false;
function afficherPreparation(texte) {
  if (preparationAffichee || !texte) return;
  preparationAffichee = true;
  nouvelleLigne('action').textContent = texte;
  defiler();
}
// Le banc d'essai : apres un changement, en temps calme ; une demande de l'utilisateur l'arrete net.
function afficherBanc(ev) {
  const texte = ev.etat === 'debut' ? T('ui.agent_v2.banc_d_essai_je_verifie')
    : ev.etat === 'abandon' ? T('ui.agent_v2.banc_d_essai_interrompu_ta')
    : ev.etat === 'erreur' ? `${T('ui.agent_v2.banc_d_essai_arrete_v1', {v1: ev.texte})}` : ev.texte;
  nouvelleLigne('action').textContent = texte;
  defiler();
}
const SORTES_LECON = { fait: '🧠 Carnet', piege: T('ui.agent_v2.piege'), methode: T('ui.agent_v2.nouvelle_fiche'), fiche: T('ui.agent_v2.fiche_amelioree'),
  fusion: '🔗 Fusion', remplacement: '✏ Remplacement', outil: T('ui.agent_v2.outil_forge'), exemple: '🧭 Exemple', choix: '❓ Choix', voie: '🛤 Voie',
  signalement: T('ui.agent_v2.a_regarder'), proposition: '💡 Proposition', lien: '🧷 Lien', a_revoir: T('ui.agent_v2.a_revoir') };
const ORIGINES_LECON = { relecture: T('ui.agent_v2.relecture_de_fin_de_mission'), mission: T('ui.agent_v2.note_pendant_une_mission'), reve: T('ui.agent_v2.reve'),
  programme: T('ui.agent_v2.mission_reussie'), question: T('ui.agent_v2.tes_reponses_a_une_question'), aiguillage: T('ui.agent_v2.reponse_rapide_corrigee'),
  bibliothecaire: T('ui.agent_v2.bibliothecaire'), exploration: T('ui.agent_v2.exploration_du_pc'), transfert: T('ui.agent_v2.transmis_par_claude'),
  socle: T('ui.agent_v2.un_fait_dont_il_dependait') };
SORTES_LECON.oubli = '🗑 Oubli';
function preparerVoletLecons() {
  const volet = document.createElement('div');
  volet.className = 'right-accordion memory-explorer-accordion';
  volet.innerHTML = `
    <div class="accordion-header memory-header connected" data-target="lecons-list">
      <span class="memory-label"><i class="fas fa-graduation-cap"></i> ${T('ui.agent_v2.ce_que_j_ai_appris')}</span><span class="triangle">▶</span>
    </div>
    <div id="lecons-list" class="accordion-content">
      <div id="lecons-stats" class="memory-stats-bar"></div>
      <div id="lecons-arbre" class="memory-tree" style="max-height:360px;overflow-y:auto"></div>
    </div>`;
  $('right-panel').appendChild(volet);
  const entete = volet.querySelector('.accordion-header');
  entete.addEventListener('click', () => { $('lecons-list').classList.toggle('open'); entete.classList.toggle('open'); });
}
async function chargerLecons() {
  const liste = await api().lecons_lister();
  const enPlace = liste.filter((l) => l.etat === 'gardee').length;
  $('lecons-stats').innerHTML = `<span class="memory-total">${T('ui.agent_v2.v1_lecon_s_en_place', {v1: enPlace, v2: liste.length - enPlace})}</span>`;
  $('lecons-arbre').innerHTML = liste.length ? liste.map((l) => `
    <div class="memory-doc" style="${l.etat === 'gardee' ? '' : 'opacity:0.5'}">
      <strong>${SORTES_LECON[l.sorte] || echapper(l.sorte)}</strong>
      <small>${echapper(dateLisible(l.quand))} · ${ORIGINES_LECON[l.origine] || echapper(l.origine)}</small><br>
      ${echapper(l.libelle)}<br>
      ${l.en_attente ? `<button class="mission-btn" style="margin-top:4px;margin-right:4px" data-lecon="${l.id}" data-action="garder">${T('ui.agent_v2.garder')}</button>` : ''}
      <button class="mission-btn" style="margin-top:4px" data-lecon="${l.id}" data-action="${l.etat === 'gardee' ? 'retirer' : 'remettre'}">
        ${l.etat === 'gardee' ? T('ui.agent_v2.retirer') : T('ui.agent_v2.remettre')}</button></div>`).join('')
    : `<div class="memory-empty">${T('ui.agent_v2.rien_d_appris_pour_l')}</div>`;
  $('lecons-arbre').querySelectorAll('[data-lecon]').forEach((b) => b.addEventListener('click', async () => {
    const action = { retirer: 'lecon_retirer', remettre: 'lecon_remettre', garder: 'lecon_garder' }[b.dataset.action];
    const r = await api()[action](b.dataset.lecon);
    nouvelleLigne('action').textContent = `📘 ${r.ok ? r.texte : '⚠ ' + r.texte}`;
    defiler();
    chargerLecons(); chargerCarnet(); chargerCompetences();
  }));
}

// ---------- volet Historique : reprendre une conversation la ou on s'etait arrete (12/11/2026) ----------
function preparerVoletHistorique() {
  const volet = document.createElement('div');
  volet.className = T('ui.agent_v2.right_accordion_memory_explorer_accordion');
  volet.innerHTML = `
    <div class="accordion-header memory-header connected open" data-target="historique-list">
      <span class="memory-label"><i class="fas fa-history"></i> ${T('ui.agent_v2.historique')}</span><span class="triangle">▶</span>
    </div>
    <div id="historique-list" class="accordion-content open">
      <div id="historique-stats" class="memory-stats-bar"></div>
      <div id="historique-arbre" class="memory-tree" style="max-height:320px;overflow-y:auto"></div>
    </div>`;
  $('right-panel').prepend(volet);
  const entete = volet.querySelector('.accordion-header');
  entete.addEventListener('click', () => { $('historique-list').classList.toggle('open'); entete.classList.toggle('open'); });
}
async function chargerHistorique() {
  const liste = await api().conversations_lister();
  $('historique-stats').innerHTML = `<span class="memory-total">${T('ui.agent_v2.v1_conversation_s_clique_pour', {v1: liste.length})}</span>`;
  $('historique-arbre').innerHTML = liste.length ? liste.map((c) => `
    <div class="memory-doc" data-conversation="${c.id}" title="${T('ui.agent_v2.commencee_v1_v2_message_s', {v1: echapper(dateLisible(c.debut)), v2: c.nombre})}"
      style="cursor:pointer;${c.actuelle ? 'border-left:3px solid #00ffaa;background:rgba(0,255,170,0.08)' : ''}">
      💬 <strong>${echapper(c.titre)}</strong><br><small>${echapper(dateLisible(c.derniere))}${c.actuelle ? ` · ${T('ui.agent_v2.en_cours')}` : ''}</small></div>`).join('')
    : `<div class="memory-empty">${T('ui.agent_v2.aucune_conversation_pour_l_instant')}</div>`;
  $('historique-arbre').querySelectorAll('[data-conversation]').forEach((el) => el.addEventListener('click', () => reprendreConversation(el.dataset.conversation)));
}
function afficherConversation(messages) {
  couperVoix();
  preparerColonne();
  Object.keys(celluleEnCours).forEach((k) => delete celluleEnCours[k]);
  majJaugeMemoire(0, 0);   // la jauge se remet a jour au prochain message
  messages.forEach((m) => {
    const c = nouvelleLigne(m.genre === 'outils' ? 'action' : 'response');
    c.textContent = m.genre === 'demande' ? `🧑 ${m.texte}` : m.genre === 'outils' ? `🔧 ${m.texte}` : m.texte;
    if (m.genre === 'demande') c.style.opacity = '0.75';
  });
}
// ---------- reprise apres plantage : proposer de reprendre la mission interrompue (12/11/2026) ----------
async function proposerReprise() {
  const mi = await api().mission_interrompue();
  if (!mi) return;
  const c = nouvelleLigne('action');
  c.innerHTML = `${T('ui.agent_v2.ta_derniere_mission_s_est', {v1: echapper(dateLisible(mi.quand))})}<br>« ${echapper(mi.demande.slice(0, 400))} »<br>`;
  const bouton = (libelle, action) => {
    const b = document.createElement('button');
    b.className = 'mission-btn';
    b.style.margin = '6px 6px 0 0';
    b.textContent = libelle;
    b.addEventListener('click', action);
    c.appendChild(b);
  };
  bouton(T('ui.agent_v2.reprendre_la_mission'), async () => {
    const r = await api().reprendre_mission(mi.id);
    agentCourant = 'chef';
    if (!r.ok) { nouvelleLigne('response').textContent = `⚠ ${r.raison}`; defiler(); return; }
    afficherConversation(r.messages);
    nouvelleLigne('response').textContent = T('ui.agent_v2.reprise_de_la_mission_interrompue_2');
    $('chat-send').disabled = true;
    chargerHistorique();
  });
  bouton(T('ui.agent_v2.abandonner'), async () => {
    await api().abandonner_mission(mi.id);
    c.textContent = T('ui.agent_v2.mission_interrompue_abandonnee');
  });
  defiler();
}
async function reprendreConversation(id) {
  const r = await api().conversation_reprendre(id);
  agentCourant = 'chef';
  if (!r.ok) { nouvelleLigne('response').textContent = `⚠ ${r.raison}`; defiler(); return; }
  afficherConversation(r.messages);
  nouvelleLigne('response').textContent = T('ui.agent_v2.conversation_reprise_continue_la_ou');
  defiler();
  chargerHistorique();
  $('chat-input').focus();
}

// ---------- taches planifiees : en bas du panneau Mission ----------
function preparerVoletTaches() {
  const zone = document.createElement('div');
  zone.className = 'mission-taches-zone';
  zone.innerHTML = `
    <div class="mission-taches-titre"><span>${T('ui.agent_v2.taches_planifiees')}</span><span id="taches-nombre" class="mission-taches-progression"></span></div>
    <div id="taches-planifiees" class="mission-taches-liste"></div>`;
  document.querySelector('.dashboard-mission').appendChild(zone);
}
function dateLisible(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  const auj = new Date();
  const demain = new Date(auj.getTime() + 86400000);
  const heure = d.toLocaleTimeString(LANGUE, { hour: '2-digit', minute: '2-digit' });
  if (d.toDateString() === auj.toDateString()) return `${T('ui.agent_v2.aujourd_hui_a_v1', {v1: heure})}`;
  if (d.toDateString() === demain.toDateString()) return `${T('ui.agent_v2.demain_a_v1', {v1: heure})}`;
  return T('ui.agent_v2.date_a_heure', {v1: d.toLocaleDateString(LANGUE, { weekday: 'long', day: 'numeric', month: 'long' }), v2: heure});
}
async function chargerTaches() {
  const liste = await api().taches_lister();
  $('taches-nombre').textContent = liste.length ? `${liste.length}` : '';
  $('taches-planifiees').innerHTML = liste.length ? liste.map((t) => `
    <div class="mission-tache-item a-faire" title="${echapper(t.consigne)}">
      <div class="tache-indicateur a-faire">⏰</div>
      <div class="tache-contenu"><div class="tache-titre">${echapper(t.titre)}</div>
        <div class="tache-description">${echapper(t.rythme_lisible)} · prochaine : ${echapper(dateLisible(t.prochaine))}</div></div>
      <button class="mission-btn danger-outline" data-tache="${t.id}" title="${T('ui.agent_v2.retirer_cette_tache')}" style="margin-left:auto">
        <i class="fas fa-times"></i></button>
    </div>`).join('')
    : `<div class="taches-vide"><i class="fas fa-clock"></i><span>${T('ui.agent_v2.aucune_tache_demande_par_exemple')}</span></div>`;
  $('taches-planifiees').querySelectorAll('[data-tache]').forEach((b) => b.addEventListener('click', async () => {
    await api().tache_supprimer(b.dataset.tache);
    chargerTaches();
  }));
}


// ---------- clic droit : menu « Copier » / « Coller » (demandes de l'utilisateur du 11/11/2026) ----------
// La fenetre pywebview n'affiche pas de menu natif au clic droit : on en dessine un petit.
// « Copier » si du texte est surligne ; « Coller » si le clic droit tombe dans une zone ou l'on peut ecrire.
(function menuClicDroit() {
  const menu = document.createElement('div');
  menu.style.cssText = 'position:fixed;z-index:99999;display:none;min-width:150px;padding:4px;border-radius:8px;'
    + 'background:#1e2330;border:1px solid rgba(255,255,255,0.15);box-shadow:0 6px 20px rgba(0,0,0,0.5);'
    + 'font-size:14px;color:#fff;user-select:none';
  const ligne = (action, icone, libelle) => `<div data-action="${action}" style="padding:8px 12px;border-radius:6px;`
    + `cursor:pointer"><i class="fas ${icone}" style="margin-right:8px;width:14px"></i>${libelle}</div>`;
  menu.innerHTML = ligne('copier', 'fa-copy', T('ui.agent_v2.copier')) + ligne('coller', 'fa-paste', T('ui.agent_v2.coller'));
  document.body.appendChild(menu);
  const [itemCopier, itemColler] = menu.children;
  for (const it of menu.children) {
    it.addEventListener('mouseenter', () => { it.style.background = 'rgba(0,255,170,0.15)'; });
    it.addEventListener('mouseleave', () => { it.style.background = 'transparent'; });
  }
  let texte = '';
  let champ = null;   // zone de saisie visee par « Coller »

  const editable = (el) => el && ((el.tagName === 'TEXTAREA') || (el.tagName === 'INPUT'
    && /^(text|search|url|email|)$/i.test(el.type || ''))) && !el.disabled && !el.readOnly;
  const cacher = () => { menu.style.display = 'none'; };

  async function copier(t) {
    try { await navigator.clipboard.writeText(t); return; } catch (e) { /* repli ci-dessous */ }
    const zone = document.createElement('textarea');
    zone.value = t; zone.style.cssText = 'position:fixed;left:-9999px';
    document.body.appendChild(zone); zone.select(); document.execCommand('copy'); zone.remove();
  }
  async function lirePressePapiers() {
    // Lu par le programme (app.py) : dans la fenetre, la lecture par la page peut ouvrir une demande d'autorisation.
    try { return (await api().presse_papiers()) || ''; } catch (e) { return ''; }
  }

  document.addEventListener('contextmenu', (e) => {
    champ = editable(e.target) ? e.target : null;
    texte = champ ? champ.value.substring(champ.selectionStart, champ.selectionEnd) : String(window.getSelection());
    if (!texte && !champ) { cacher(); return; }   // ni texte surligne ni zone de saisie : pas de menu
    e.preventDefault();
    itemCopier.style.display = texte ? 'block' : 'none';
    itemColler.style.display = champ ? 'block' : 'none';
    menu.style.display = 'block';
    menu.style.left = `${Math.min(e.clientX, window.innerWidth - 170)}px`;
    menu.style.top = `${Math.min(e.clientY, window.innerHeight - 100)}px`;
  });
  // mousedown + preventDefault : la selection et le curseur restent en place pendant le clic sur le menu
  itemCopier.addEventListener('mousedown', async (e) => {
    e.preventDefault(); e.stopPropagation();
    await copier(texte);
    cacher();
  });
  itemColler.addEventListener('mousedown', async (e) => {
    e.preventDefault(); e.stopPropagation();
    cacher();
    const cible = champ;
    const t = await lirePressePapiers();
    if (!cible || !t) return;
    cible.focus();
    cible.setRangeText(t, cible.selectionStart, cible.selectionEnd, 'end');   // remplace la selection eventuelle
    cible.dispatchEvent(new Event('input', { bubbles: true }));
  });
  document.addEventListener('mousedown', (e) => { if (!menu.contains(e.target)) cacher(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') cacher(); });
  window.addEventListener('blur', cacher);
})();

// ---------- panneaux lateraux rabattables (26/11/2026) ----------
// Agents, Memoire et Mission se replient en une fine barre verticale pour laisser toute la place au flux.
// Clic sur la fleche (ou sur la barre repliee) pour deplier. L'etat est garde d'une ouverture a l'autre.
(function panneauxRabattables() {
  const disposition = document.querySelector('.dashboard-layout');
  if (!disposition) return;
  const panneaux = [
    { cle: 'gauche', el: document.querySelector('.dashboard-left'), largeur: '260px', vers: '◀', depli: '▶' },
    { cle: 'memoire', el: document.querySelector('.dashboard-right'), largeur: '300px', vers: '▶', depli: '◀' },
    { cle: 'mission', el: document.querySelector('.dashboard-mission'), largeur: '300px', vers: '▶', depli: '◀' },
  ];
  const style = document.createElement('style');
  style.textContent = `
    .panneau-replie > :not(.zone-header) { display: none !important; }
    .panneau-replie { overflow: hidden !important; cursor: pointer; }
    .panneau-replie .zone-header { height: 100%; padding: 10px 0 !important; display: flex; flex-direction: column;
      align-items: center; gap: 12px; border-bottom: none !important; }
    .panneau-replie .zone-header > :not(h2):not(.bouton-replier) { display: none !important; }
    .panneau-replie .zone-header h2 { writing-mode: vertical-rl; white-space: nowrap; font-size: 13px; margin: 0; }
    .bouton-replier { background: none; border: 1px solid rgba(0,255,170,0.35); color: #00ffaa; border-radius: 4px;
      cursor: pointer; font-size: 11px; padding: 1px 6px; margin-left: 8px; line-height: 16px; }
    .bouton-replier:hover { background: rgba(0,255,170,0.12); }`;
  document.head.appendChild(style);
  let etat = {};
  try { etat = JSON.parse(localStorage.getItem('panneaux-replies') || '{}'); } catch (e) { etat = {}; }
  function appliquer() {
    // ordre de la grille : agents, flux (1fr), memoire, mission
    const etroit = window.innerWidth <= 1330;
    const reduit = p => etat[p.cle] ?? (etroit && p.cle === 'memoire');
    const l = panneaux.map(p => reduit(p) ? '36px' : p.largeur);
    disposition.style.setProperty('grid-template-columns', `${l[0]} 1fr ${l[1]} ${l[2]}`, 'important');
    panneaux.forEach((p) => {
      if (!p.el || !p.bouton) return;
      p.el.classList.toggle('panneau-replie', reduit(p));
      p.bouton.textContent = reduit(p) ? p.depli : p.vers;
      p.bouton.title = reduit(p) ? T('ui.agent_v2.deplier_ce_panneau') : T('ui.agent_v2.replier_ce_panneau_plus_de');
    });
    try { localStorage.setItem('panneaux-replies', JSON.stringify(etat)); } catch (e) { /* sans memoire : tant pis */ }
  }
  panneaux.forEach((p) => {
    const entete = p.el && p.el.querySelector('.zone-header');
    if (!entete) return;
    p.bouton = document.createElement('button');
    p.bouton.type = 'button';
    p.bouton.className = 'bouton-replier';
    entete.appendChild(p.bouton);
    p.bouton.addEventListener('click', (e) => { e.stopPropagation(); etat[p.cle] = !p.el.classList.contains('panneau-replie'); appliquer(); });
    p.el.addEventListener('click', () => { if (p.el.classList.contains('panneau-replie')) { etat[p.cle] = false; appliquer(); } });
  });
  window.addEventListener('resize', appliquer);
  appliquer();
})();
