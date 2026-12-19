// Assistant de premier lancement (5 ecrans) et page Reglages. Tout passe par api().assistant(fonction, arguments)
// (liste fermee cote noyau, noyau/assistant.py). Aucun texte ici : tout vient des fichiers de langue (T).
const A = (fonction, ...args) => window.pywebview.api.assistant(fonction, args);
const echappe = (s) => { const d = document.createElement('div'); d.textContent = String(s ?? ''); return d.innerHTML; };
const ETAPES = ['vous', 'modele', 'autonomie', 'modules', 'admin'];
const RUBRIQUES = ['vous', 'modele', 'autonomie', 'modules', 'admin', 'cles', 'donnees', 'avance'];
let REG = null, DETECT = null, mode = 'assistant', courant = 'vous', suivi = null, modifs = {}, sourceChoisie = null;

function noter(rubrique, cle, valeur) { (modifs[rubrique] ||= {})[cle] = valeur; }
function valeurConf(rubrique, cle, defaut = '') {
  return modifs[rubrique]?.[cle] ?? REG.config[rubrique]?.[cle] ?? defaut;
}
// Moteur du modele (version 1.1.0) : ninfer quand une RTX 3090 est detectee, llama.cpp sinon. Une installation qui
// existait avant la 1.1.0 garde son moteur (llama.cpp) tant que l'utilisateur ne choisit pas ninfer.
function moteurChoisi() {
  const m = valeurConf('lanceur', 'moteur', '');
  if (m === 'ninfer' && DETECT && !DETECT.ninfer_possible) return 'llama';
  return m || (DETECT?.ninfer_possible && !REG.config.premier_lancement_fait ? 'ninfer' : 'llama');
}
function go(octets) { return (octets / 1073741824).toFixed(1).replace('.', T('as.separateur_decimal')); }

// ---------- squelette commun ----------
function voile() {
  let v = document.getElementById('as-voile');
  if (!v) {
    v = document.createElement('div');
    v.id = 'as-voile';
    v.className = 'as-voile';
    document.body.appendChild(v);
  }
  return v;
}

async function ouvrirAssistant(etape = 'vous') {
  mode = 'assistant';
  REG = await A('reglages_lire');
  courant = ETAPES.includes(etape) ? etape : 'vous';
  dessiner();
}

async function ouvrirReglages(rubrique = 'vous') {
  mode = 'reglages';
  REG = await A('reglages_lire');
  courant = rubrique;
  dessiner();
}

function fermer() { voile().hidden = true; clearInterval(suivi); suivi = null; }

function dessiner() {
  const v = voile();
  v.hidden = false;
  modifs = {};
  const contenu = SECTIONS[courant]();
  if (mode === 'assistant') {
    const i = ETAPES.indexOf(courant);
    v.innerHTML = `<div class="as-fenetre" role="dialog" aria-modal="true">
      <div class="as-barre"><span class="as-nom">${T('as.titre_' + courant)}</span>
        ${REG.config.premier_lancement_fait ? `<button class="as-btn petit discret" id="as-quitter">✕ ${T('as.quitter_assistant')}</button>` : ''}
        <div class="as-etapes">${ETAPES.map((e, k) => `<span class="${k < i ? 'fait' : k === i ? 'ici' : ''}">${k + 1} ${T('as.onglet_' + e)}${k < i ? ' ✓' : ''}</span>`).join('')}</div></div>
      <div class="as-corps">${contenu}</div>
      <div class="as-pied">
        <button class="as-btn discret" id="as-retour" ${i === 0 ? 'hidden' : ''}>${T('as.retour')}</button>
        ${courant === 'admin' ? `<button class="as-btn" id="as-passer">${T('as.passer')}</button>` : '<span></span>'}
        <button class="as-btn principal" id="as-suivant">${i === ETAPES.length - 1 ? T('as.terminer') : T('as.suivant_' + ETAPES[i + 1])}</button>
      </div></div>`;
    v.querySelector('#as-retour').onclick = async () => { await enregistrer(); courant = ETAPES[i - 1]; dessiner(); };
    v.querySelector('#as-suivant').onclick = async (e) => {
      try {
        if (!(await enregistrer())) return;
        if (i === ETAPES.length - 1) { await A('terminer_assistant'); return; }
        courant = ETAPES[i + 1]; dessiner();
      } catch (erreur) {   // ne jamais laisser l'utilisateur bloque sans explication
        e.target.insertAdjacentText('beforebegin', `${T('as.erreur_enregistrement')} ${erreur?.message || erreur} `);
      }
    };
    const quitter = v.querySelector('#as-quitter');
    if (quitter) quitter.onclick = () => ouvrirReglages('avance');   // les ecrans deja valides restent enregistres
    const passer = v.querySelector('#as-passer');
    if (passer) passer.onclick = async () => { await enregistrer(); await A('terminer_assistant'); };
  } else {
    v.innerHTML = `<div class="as-fenetre" role="dialog" aria-modal="true" style="height:min(760px,100%)">
      <div class="as-barre"><span class="as-nom">${T('as.reglages')}</span>
        <button class="as-btn petit discret" id="as-fermer">✕ ${T('as.fermer')}</button></div>
      <div class="as-reglages">
        <aside>${RUBRIQUES.map((r) => `<button data-rubrique="${r}" class="${r === courant ? 'ici' : ''}">${T('as.rubrique_' + r)}</button>`).join('')}</aside>
        <div class="as-corps">${contenu}
          <div id="as-redemarrer"></div>
          ${['cles', 'donnees', 'avance'].includes(courant) ? '' : `<div class="as-ligne" style="justify-content:flex-end">
            <button class="as-btn principal" id="as-enregistrer">${T('as.enregistrer')}</button></div>`}
        </div></div></div>`;
    v.querySelector('#as-fermer').onclick = fermer;
    v.querySelectorAll('[data-rubrique]').forEach((b) => b.onclick = () => { courant = b.dataset.rubrique; dessiner(); });
    const bouton = v.querySelector('#as-enregistrer');
    if (bouton) bouton.onclick = async () => {
      const r = await enregistrer();
      if (r && r.redemarrer) {
        v.querySelector('#as-redemarrer').innerHTML = `<div class="as-alerte info as-ligne">${T('as.redemarrage_necessaire')}
          <button class="as-btn petit principal" id="as-relancer">${T('as.redemarrer_maintenant')}</button></div>`;
        v.querySelector('#as-relancer').onclick = () => A('relancer');
      } else if (r) {
        v.querySelector('#as-redemarrer').innerHTML = `<div class="as-alerte vert">${T('as.enregistre')}</div>`;
      }
    };
  }
  (LIENS[courant] || (() => {}))(v);
  suivreProgression();
}

async function enregistrer() {
  if (!Object.keys(modifs).length) return { ok: true, redemarrer: false };
  const r = await A('reglages_enregistrer', modifs);
  REG = await A('reglages_lire');
  modifs = {};
  return r;
}

// ---------- progression des telechargements et installations ----------
function suivreProgression() {
  clearInterval(suivi);
  suivi = setInterval(async () => {
    const zones = document.querySelectorAll('[data-travail]');
    if (!zones.length) return;
    const travaux = await A('progression');
    zones.forEach((z) => {
      const t = travaux[z.dataset.travail];
      if (!t) return;
      const barre = z.querySelector('.as-progression i'), texte = z.querySelector('.as-etat');
      if (barre && t.total) barre.style.width = `${Math.min(100, (100 * t.fait) / t.total)}%`;
      if (barre && t.etat === 'termine') barre.style.width = '100%';
      if (texte) {
        const chiffres = t.total && t.etat === 'en cours' ? ` · ${go(t.fait)} / ${go(t.total)} ${T('as.unite_go')}` : '';
        texte.textContent = (t.etat === 'erreur' ? '✕ ' : t.etat === 'termine' ? '✓ ' : '') + t.message + chiffres;
        texte.className = `as-etat as-mono ${t.etat === 'erreur' ? 'p-licence' : t.etat === 'termine' ? 'p-local' : 'as-gris'}`;
      }
    });
  }, 1000);
}
const zoneTravail = (id) => `<div data-travail="${id}" style="display:grid;gap:6px"><div class="as-progression"><i></i></div>
  <span class="as-etat as-mono as-gris"></span></div>`;

// ---------- un composant externe : licence en clair, case J'accepte, bouton Installer ----------
function composant(id, options = {}) {
  const c = REG.composants[id];
  return `<div class="as-licence" data-composant="${id}">
    <div class="as-ligne"><b>${echappe(c.nom)}</b><span class="as-pastille p-licence">${echappe(c.licence)}</span>
      <span class="as-mono as-gris">${c.taille_go ? `≈ ${String(c.taille_go).replace('.', T('as.separateur_decimal'))} ${T('as.unite_go')}` : ''}</span></div>
    <span class="as-gris">${echappe(c.texte)}</span>
    ${c.lien ? `<span class="as-mono as-gris">${T('as.licence_complete')} ${echappe(c.lien)}</span>` : ''}
    <label><input type="checkbox" data-accepte="${id}"> ${echappe(c.case || T('as.j_accepte'))}</label>
    <div class="as-ligne"><button class="as-btn ${c.admin ? 'bouclier' : ''}" data-installer="${id}" disabled>
      ${c.admin ? '🛡 ' + T('as.installer_admin') : T('as.installer')}</button></div>
    ${zoneTravail(id)}</div>`;
}
function lierComposants(racine, optionsPar = {}) {
  racine.querySelectorAll('[data-accepte]').forEach((caseAccepte) => {
    const bouton = racine.querySelector(`[data-installer="${caseAccepte.dataset.accepte}"]`);
    caseAccepte.onchange = () => { bouton.disabled = !caseAccepte.checked; };
    bouton.onclick = async () => {
      const id = bouton.dataset.installer;
      bouton.disabled = true;
      const r = await A('installer_composant', id, caseAccepte.checked, (optionsPar[id] || (() => ({})))());
      const etat = racine.querySelector(`[data-travail="${id}"] .as-etat`);
      if (r && r.message && etat) etat.textContent = r.message;
      if (r && r.ok === false) bouton.disabled = false;
    };
  });
}

// ---------- Docker Desktop (recherche web, messagerie, n8n) et n8n ----------
const MODULES_DOCKER = ['recherche', 'messagerie', 'n8n'];
const moduleCoche = (v, id) => !!v.querySelector(`[data-module="${id}"]`)?.checked;

// attend la fin d'un travail en fond (progression), puis appelle suite() s'il a reussi
function attendreFin(id, suite) {
  const minuteur = setInterval(async () => {
    const t = (await A('progression'))[id];
    if (t && (t.etat === 'termine' || t.etat === 'erreur')) { clearInterval(minuteur); if (t.etat === 'termine') suite(); }
  }, 2000);
}

function boutonRedemarrer() {
  return `<div class="as-ligne" id="as-zone-redemarrage"><button class="as-btn danger" id="as-redemarrer-pc">${T('docker.redemarrer')}</button></div>`;
}
function lierRedemarrer(zone) {
  const b = zone.querySelector('#as-redemarrer-pc');
  if (!b) return;
  b.onclick = () => {   // confirmation dans la page, avec l'avertissement en clair
    const z = zone.querySelector('#as-zone-redemarrage');
    z.innerHTML = `<div class="as-alerte rouge">${T('docker.confirmer_redemarrage')}</div>
      <button class="as-btn danger" id="as-oui-redemarrer">${T('docker.redemarrer_dans_60')}</button>
      <button class="as-btn discret" id="as-non-redemarrer">${T('as.annuler')}</button>`;
    z.querySelector('#as-non-redemarrer').onclick = () => { z.outerHTML = boutonRedemarrer(); lierRedemarrer(zone); };
    z.querySelector('#as-oui-redemarrer').onclick = async () => {
      await enregistrer();
      const r = await A('redemarrer_windows', courant, mode);
      z.innerHTML = r.ok ? `<div class="as-alerte info">${T('docker.redemarrage_programme')}</div>
          <button class="as-btn discret" id="as-annuler-redemarrage">${T('docker.annuler_redemarrage')}</button>`
        : `<div class="as-alerte rouge">${T('docker.redemarrage_impossible')}</div>`;
      const annuler = z.querySelector('#as-annuler-redemarrage');
      if (annuler) annuler.onclick = async () => { await A('annuler_redemarrage'); z.outerHTML = boutonRedemarrer(); lierRedemarrer(zone); };
    };
  };
}

async function dessinerDocker(v) {
  const zone = v.querySelector('#as-docker');
  if (!zone) return;
  if (!MODULES_DOCKER.some((m) => moduleCoche(v, m))) { zone.innerHTML = ''; return; }
  zone.innerHTML = `<div class="as-carte"><h3>${T('docker.titre')}</h3><p class="as-gris">${T('docker.verification')}</p></div>`;
  const { etat } = await A('etat_docker');
  const corps = {
    absent: `<p>${T('docker.absent')}</p>${composant('docker')}`,
    sans_droits: `<p>${T('docker.pas_membre')}</p>
      <div class="as-ligne"><button class="as-btn bouclier" id="as-docker-groupe">🛡 ${T('docker.ajouter_compte')}</button></div>`,
    a_reconnecter: `<p>${T('docker.reconnecter')}</p>${boutonRedemarrer()}`,
    redemarrage: `<div class="as-alerte">${T('docker.avant_redemarrage')}</div>${boutonRedemarrer()}`,
    arrete: `<p>${T('docker.arrete')}</p>
      <div class="as-ligne"><button class="as-btn principal" id="as-docker-demarrer">${T('docker.demarrer')}</button></div>${zoneTravail('docker_demarrage')}`,
    pret: `<p class="p-local">✓ ${T('docker.pret')}</p>
      <div class="as-ligne"><button class="as-btn" id="as-docker-demarrer">${T('docker.lancer_conteneurs')}</button></div>${zoneTravail('docker_demarrage')}`,
  }[etat] || `<p>${T('docker.inconnu')}</p>`;
  zone.innerHTML = `<div class="as-carte"><h3>${T('docker.titre')}</h3>${corps}</div>`;
  lierComposants(zone, { docker: () => ({ etape: courant }) });
  const installer = zone.querySelector('[data-installer="docker"]');
  if (installer) installer.addEventListener('click', () => attendreFin('docker', () => dessinerDocker(v)));
  lierRedemarrer(zone);
  const groupe = zone.querySelector('#as-docker-groupe');
  if (groupe) groupe.onclick = async () => {
    const r = await A('lancer_admin', 'ajouter_docker_users.ps1');
    groupe.parentElement.innerHTML = `<div class="as-alerte info">${echappe(r.message)} ${T('docker.apres_ajout')}</div>${boutonRedemarrer()}`;
    lierRedemarrer(zone);
  };
  const demarrer = zone.querySelector('#as-docker-demarrer');
  if (demarrer) demarrer.onclick = async () => {
    demarrer.disabled = true;
    await enregistrer();
    await A('demarrer_docker', MODULES_DOCKER.filter((m) => moduleCoche(v, m)));
    attendreFin('docker_demarrage', () => { dessinerDocker(v); dessinerN8n(v); });
  };
  suivreProgression();
}

async function dessinerN8n(v) {
  const zone = v.querySelector('#as-n8n');
  if (!zone) return;
  if (!moduleCoche(v, 'n8n')) { zone.innerHTML = ''; return; }
  const e = await A('etat_n8n');
  if (!e.repond) {
    zone.innerHTML = `<p class="as-gris">${T('n8n.docker_au_dessous')}</p>${composant('n8n')}`;
    lierComposants(zone);
    zone.querySelector('[data-installer="n8n"]').addEventListener('click', () => attendreFin('n8n', () => dessinerN8n(v)));
    suivreProgression();
    return;
  }
  zone.innerHTML = e.actif && e.cle ? `<div class="as-alerte vert">✓ ${T('n8n.connecte')}</div>` : `
    <ol class="as-etapes-guide">
      <li>${T('n8n.etape_ouvrir')} <button class="as-btn petit" id="as-ouvrir-n8n">${T('n8n.ouvrir')}</button></li>
      <li>${T('n8n.etape_compte')}</li>
      <li>${T('n8n.etape_jeton')}</li>
      <li>${T('n8n.etape_workflows')}</li>
      <li>${T('n8n.etape_coller')}</li>
    </ol>
    ${cle('n8n-cle-mcp.txt', '')}
    <div class="as-ligne"><button class="as-btn principal" id="as-tester-n8n">${T('n8n.tester')}</button></div>
    <div id="as-resultat-n8n"></div>`;
  lierCles(zone);
  const ouvrir = zone.querySelector('#as-ouvrir-n8n');
  if (ouvrir) ouvrir.onclick = () => A('ouvrir_n8n');
  const tester = zone.querySelector('#as-tester-n8n');
  if (tester) tester.onclick = async () => {
    tester.disabled = true;
    const r = await A('tester_n8n');
    zone.querySelector('#as-resultat-n8n').innerHTML = `<div class="as-alerte ${r.ok ? 'vert' : 'rouge'}">${echappe(r.message)}</div>`;
    tester.disabled = false;
    if (r.ok) REG = await A('reglages_lire');
  };
}

// ---------- confirmation integree a la page (pas de confirm()) ----------
function confirmer(bouton, texte, action) {
  const zone = document.createElement('span');
  zone.className = 'as-confirmer';
  zone.innerHTML = `<span class="as-alerte rouge">${texte}</span>
    <button class="as-btn petit danger">${T('as.oui_confirmer')}</button><button class="as-btn petit discret">${T('as.annuler')}</button>`;
  bouton.replaceWith(zone);
  const [oui, non] = zone.querySelectorAll('button');
  non.onclick = () => zone.replaceWith(bouton);
  oui.onclick = async () => { oui.disabled = true; await action(); dessiner(); };
}

// ---------- les rubriques ----------
const SECTIONS = {
  vous: () => `<h2>${T('as.vous_titre')}</h2><p class="as-sous">${T('as.vous_sous')}</p>
    <label class="as-champ" for="as-langue">${T('as.langue')}
      <select id="as-langue">${Object.entries(REG.langues).map(([c, n]) => `<option value="${c}" ${c === REG.langue ? 'selected' : ''}>${echappe(n)}</option>`).join('')}</select>
      <small>${T('as.langue_aide')}</small></label>
    <label class="as-champ" for="as-prenom">${T('as.prenom')}
      <input type="text" id="as-prenom" value="${echappe(valeurConf('utilisateur', 'prenom'))}">
      <small>${T('as.prenom_aide')}</small></label>
    <label class="as-champ" for="as-sortie">${T('as.sortie')}
      <span class="as-saisie"><input type="text" id="as-sortie" value="${echappe(valeurConf('utilisateur', 'dossier_sortie'))}">
      <button class="as-btn" id="as-parcourir">${T('as.parcourir')}</button></span>
      <small>${T('as.sortie_aide')}</small></label>
    <div class="as-alerte info">${T('as.zone_installation')}</div>`,

  modele: () => {
    if (!DETECT) return `<p class="as-gris">${T('as.detection_en_cours')}</p>`;
    const ni = moteurChoisi() === 'ninfer';
    const p = ni ? DETECT.palier_ninfer : DETECT.palier, pr = DETECT.principale;
    const mp = ni ? DETECT.moteur_present_ninfer : DETECT.moteur_present;
    const actuel = String(valeurConf('lanceur', 'modele') || '');
    const source = ni ? 'conseille' : (sourceChoisie || (actuel && !(p && actuel.endsWith(p.fichier)) ? 'gguf' : (p ? 'conseille' : 'gguf')));
    const carteDefaut = ni ? DETECT.carte_ninfer : (pr?.index ?? 0);
    const cartes = DETECT.cartes.map((c) => `<option value="${c.index}" ${String(valeurConf('lanceur', 'carte_principale', '') === '' ? carteDefaut : valeurConf('lanceur', 'carte_principale')) === String(c.index) ? 'selected' : ''}>
      ${echappe(c.nom)} — ${String(c.memoire_go).replace('.', T('as.separateur_decimal'))} ${T('as.unite_go')}</option>`).join('');
    return `<h2>${T('as.modele_titre')}</h2><p class="as-sous">${T('as.modele_sous')}</p>
      ${pr ? `<div class="as-detection"><div class="chiffre">${String(pr.memoire_go).replace('.', T('as.separateur_decimal'))} ${T('as.unite_go')}</div>
        <div>${DETECT.cartes.map((c) => `<b>${echappe(c.nom)}</b> · ${String(c.memoire_go).replace('.', T('as.separateur_decimal'))} ${T('as.unite_go')}
          <span class="as-mono as-gris">(${T('as.libres', { v1: String(c.libre_go).replace('.', T('as.separateur_decimal')) })} · ${T('as.pilote')} ${echappe(c.pilote)})</span>`).join('<br>')}
          <br><span class="as-mono as-gris">${T('as.ram_disque', { v1: DETECT.ram_go, v2: DETECT.disque_libre_go })}</span></div></div>` : ''}
      ${DETECT.refus ? `<div class="as-alerte rouge">${echappe(DETECT.refus)}</div>` : ''}
      ${DETECT.ninfer_possible ? `<div class="as-carte ${ni ? 'choisie' : ''}"><h3>${T('as.ninfer_titre')} <span class="as-pastille p-reco">${T('as.recommande')}</span></h3>
        <p>${T('as.ninfer_texte')}</p>
        <label class="as-champ" for="as-choix-moteur">${T('as.moteur_choix')}<select id="as-choix-moteur">
          <option value="ninfer" ${ni ? 'selected' : ''}>${T('as.moteur_option_ninfer')}</option>
          <option value="llama" ${ni ? '' : 'selected'}>${T('as.moteur_option_llama')}</option></select></label></div>` : ''}
      <div class="as-table-zone"><table class="as-paliers">
        <tr><th>${T('as.col_carte')}</th><th>${T('as.col_modele')}</th><th>${T('as.col_fichiers')}</th><th>${T('as.col_contexte')}</th><th>${T('as.col_verdict')}</th></tr>
        ${DETECT.paliers.map((x) => `<tr class="${p && x.id === p.id ? 'ici' : ''}"><td>${T('as.palier_' + x.id)}</td><td>${echappe(x.nom)}</td>
          <td class="as-mono">${String(x.taille_go).replace('.', T('as.separateur_decimal'))}${x.mmproj_go ? ' + ' + String(x.mmproj_go).replace('.', T('as.separateur_decimal')) : ''} ${T('as.unite_go')}</td>
          <td class="as-mono">${x.contexte.toLocaleString(LANGUE)}</td><td><span class="as-pastille ${{ complet: 'p-local', utilisable: 'p-reco', limite: 'p-envoi' }[x.verdict] || 'p-licence'}">${T('as.verdict_' + x.verdict)}</span></td></tr>`).join('')}
        <tr><td>${T('as.palier_sans')}</td><td colspan="3">${T('as.sans_nvidia')}</td><td><span class="as-pastille p-licence">${T('as.verdict_non_pris_en_charge')}</span></td></tr>
      </table></div>
      <p class="as-mono as-gris" style="margin:0">${T('as.mesure_estime')}</p>
      <label class="as-champ" for="as-source" ${ni ? 'hidden' : ''}>${T('as.source')}
        <select id="as-source"><option value="conseille" ${source === 'conseille' ? 'selected' : ''} ${p ? '' : 'disabled'}>${T('as.source_conseille')}</option>
          <option value="gguf" ${source === 'gguf' ? 'selected' : ''}>${T('as.source_gguf')}</option></select></label>
      <div id="as-zone-source"></div>
      <div class="as-grille">
        <label class="as-champ" for="as-carte">${T('as.carte_modele')}<select id="as-carte" ${cartes ? '' : 'disabled'}>${cartes}</select></label>
        <label class="as-champ" for="as-contexte">${T('as.contexte')}<select id="as-contexte">${(ni ? DETECT.contextes_ninfer : DETECT.contextes).map((c) =>
          `<option value="${c}" ${Number(valeurConf('lanceur', 'contexte', 65536)) === c ? 'selected' : ''}>${T('as.contexte_option', { v1: c.toLocaleString(LANGUE) })}${c === 65536 ? ' — ' + T('as.conseille') : ''}${c === 262144 ? ' — ' + T('as.plusieurs_cartes') : ''}</option>`).join('')}</select></label>
      </div>
      <div class="as-carte"><h3>${T('as.moteur')} <span class="as-pastille p-local">${T('as.local')}</span></h3>
        <p>${T(ni ? 'as.moteur_aide_ninfer' : 'as.moteur_aide')}</p>
        <div class="as-ligne">${mp ? `<span class="as-mono p-local">✓ ${T('as.moteur_deja_installe')}</span>` : ''}<button class="as-btn ${mp ? 'discret petit' : ''}" id="as-moteur">${mp ? T('as.reinstaller') : T('as.installer_moteur')}</button><span class="as-mono as-gris" id="as-pilote"></span></div>
        ${zoneTravail('moteur')}</div>
      ${mode === 'reglages' ? `<div class="as-carte"><h3>${T('as.tester_modele')}</h3><p>${T('as.tester_modele_aide')}</p>
        <div class="as-ligne"><button class="as-btn" id="as-tester-modele">${T('as.tester')}</button></div><div id="as-test-modele" class="as-mono"></div></div>
        <details class="as-avances"><summary>${T('as.options_expertes')}</summary><div style="display:grid;gap:10px;padding-top:10px">
          ${ni ? `<label class="as-champ" for="as-exe-ninfer">${T('as.programme_ninfer')}<input type="text" id="as-exe-ninfer" value="${echappe(valeurConf('lanceur', 'ninfer_serveur'))}"></label>
          <label class="as-champ" for="as-reserve">${T('as.reserve_ninfer')}<input type="text" id="as-reserve" value="${echappe(valeurConf('lanceur', 'ninfer_reserve'))}"><small>${T('as.reserve_ninfer_aide')}</small></label>
          <label class="as-champ" for="as-reserve-go">${T('as.reserve_ninfer_go')}<input type="number" min="1" max="500" step="1" id="as-reserve-go" value="${echappe(valeurConf('lanceur', 'ninfer_reserve_go', 20))}"></label>` : ''}
          <label class="as-champ" for="as-exe">${T('as.programme_llama')}<input type="text" id="as-exe" value="${echappe(valeurConf('lanceur', 'llama_server'))}"></label>
          <label class="as-champ" for="as-port">${T('as.port')}<input type="text" id="as-port" value="${echappe(valeurConf('lanceur', 'port', 8090))}"></label>
          <label class="as-champ" for="as-repartition">${T('as.repartition')}<input type="text" id="as-repartition" value="${echappe(valeurConf('lanceur', 'cartes'))}"><small>${T('as.repartition_aide')}</small></label>
          <label class="as-champ" for="as-options">${T('as.options_supplementaires')}<input type="text" id="as-options" value="${echappe((valeurConf('lanceur', 'options_supplementaires', []) || []).join(' '))}"><small>${T('as.options_aide')}</small></label>
        </div></details>` : ''}`;
  },

  autonomie: () => `<h2>${T('as.autonomie_titre')}</h2><p class="as-sous">${T('as.autonomie_sous')}</p>
    <div style="display:grid;gap:12px">${REG.niveaux.map((n) => `<label class="as-carte as-choix ${valeurConf('autorisations', 'mode', 'prudent') === n ? 'choisie' : ''}">
      <input type="radio" name="as-niveau" value="${n}" ${valeurConf('autorisations', 'mode', 'prudent') === n ? 'checked' : ''}>
      <div><h3>${T('as.niveau_' + n)} ${n === 'prudent' ? `<span class="as-pastille p-reco">${T('as.par_defaut')}</span>` : ''}${n === 'autonome' ? `<span class="as-pastille p-envoi">${T('as.experimente')}</span>` : ''}</h3>
      <p>${T('as.niveau_' + n + '_texte')}</p></div></label>`).join('')}</div>
    <div class="as-alerte info">${T('as.toujours_actifs')}</div>
    <div class="as-carte"><h3>${T('as.propositions_titre')}</h3><p>${T('as.propositions_aide')}</p>
      <label><input type="checkbox" id="as-propositions" ${valeurConf('llm', 'propositions', false) === true ? 'checked' : ''}> ${T('as.propositions_case')}</label></div>`,

  modules: () => {
    const m = (id) => valeurConf('modules', id, false);
    const ligne = (id, pastille, classe, detail = '', actions = '') => `<div class="as-module">
      <input type="checkbox" data-module="${id}" ${m(id) ? 'checked' : ''} aria-label="${T('as.module_' + id)}">
      <div><h4>${T('as.module_' + id)} ${pastille ? `<span class="as-pastille ${classe}">${pastille}</span>` : ''}</h4><p>${T('as.module_' + id + '_texte')}</p></div>
      <div class="actions">${actions}</div>${detail ? `<div class="detail">${detail}</div>` : ''}</div>`;
    return `<h2>${T('as.modules_titre')}</h2><p class="as-sous">${T('as.modules_sous')}</p><div>
      ${ligne('vision', T('as.local'), 'p-local')}
      ${ligne('voix', T('as.envoie_microsoft'), 'p-envoi', `<label class="as-champ" for="as-voix">${T('as.voix_choix')}<select id="as-voix"><option>${T('as.chargement')}</option></select></label>
        <div class="as-alerte">${T('as.voix_avertissement')}</div>
        <details class="as-avances"><summary>${T('as.voix_secours')}</summary>${composant('xtts')}</details>`,
        `<button class="as-btn petit" id="as-tester-voix">▶ ${T('as.tester')}</button>`)}
      ${ligne('dictee', T('as.local'), 'p-local', `<label class="as-champ" for="as-carte-dictee">${T('as.carte_dictee')}<select id="as-carte-dictee"></select></label>
        <div class="as-alerte info" id="as-dictee-choix"></div>${composant('dictee')}<div id="as-test-dictee" class="as-mono"></div>`,
        `<button class="as-btn petit" id="as-tester-dictee">🎙 ${T('as.tester')}</button>`)}
      ${ligne('recherche', T('as.moteur_local'), 'p-local')}
      ${ligne('navigateur', T('as.profil_isole'), 'p-local')}
      ${ligne('windows', '', '', composant('windows_mcp'))}
      ${ligne('wikipedia', T('as.local'), 'p-local', composant('wikipedia'))}
      </div>
      <details class="as-avances"><summary>${T('as.modules_avances')}</summary><div style="padding-top:8px">
        ${ligne('cloud', T('as.envoie_donnees'), 'p-envoi', cle('openrouter.env', 'OPENROUTER_API_KEY'))}
        ${ligne('telegram', T('as.a_distance'), 'p-envoi', cle('telegram.env', 'TELEGRAM_BOT_TOKEN'))}
        ${ligne('messagerie', T('as.compte_mail'), 'p-envoi', T('as.messagerie_aide'))}
        ${ligne('hermes', '', '')}
        ${ligne('n8n', T('as.licence_non_libre'), 'p-licence', '<div id="as-n8n"></div>')}
      </div></details>
      <div id="as-docker"></div>`;
  },

  admin: () => `<h2>${T('as.admin_titre')}</h2><p class="as-sous">${T('as.admin_sous')}</p>
    <div id="as-etat-admin"></div>
    <div class="as-grille">${composant('sante')}${composant('reparation')}</div>
    ${mode === 'reglages' ? `<div class="as-carte"><h3>${T('as.reparer_titre')}</h3><p>${T('as.reparer_aide')}</p>
      <div class="as-ligne"><button class="as-btn bouclier" id="as-reparer">🛡 ${T('as.reparer_bouton')}</button></div></div>` : ''}`,

  cles: () => `<h2>${T('as.rubrique_cles')}</h2><p class="as-sous">${T('as.cles_sous')}</p><div id="as-liste-cles" class="as-mono"></div>
    ${cle('openrouter.env', 'OPENROUTER_API_KEY')}${cle('telegram.env', 'TELEGRAM_BOT_TOKEN')}${cle('n8n-cle-mcp.txt', '')}`,

  donnees: () => `<h2>${T('as.rubrique_donnees')}</h2><p class="as-sous">${T('as.donnees_sous')}</p>
    <div class="as-carte"><h3>${T('as.carnet')}</h3><div id="as-souvenirs" class="as-gris">${T('as.chargement')}</div>
      <div class="as-ligne"><button class="as-btn danger" id="as-oublier-tout">${T('as.oublier_tout')}</button></div></div>
    <div class="as-carte"><h3>${T('as.historique')}</h3><p>${T('as.historique_aide')}</p>
      <div class="as-ligne"><button class="as-btn danger" id="as-vider-historique">${T('as.vider_historique')}</button></div></div>
    <div class="as-carte"><h3>${T('as.journal')}</h3><p>${T('as.journal_aide')}</p>
      <div class="as-ligne"><button class="as-btn danger" id="as-vider-journal">${T('as.vider_journal')}</button></div></div>`,

  avance: () => `<h2>${T('as.rubrique_avance')}</h2>
    <div class="as-carte"><h3>${T('as.relancer_assistant_titre')}</h3><p>${T('as.relancer_assistant_aide')}</p>
      <div class="as-ligne"><button class="as-btn" id="as-relancer-assistant">${T('as.relancer_assistant')}</button></div></div>
    <div class="as-carte"><h3>${T('as.mises_a_jour')}</h3><p>${T('as.mises_a_jour_aide', { v1: echappe(REG.version) })}</p>
      <div class="as-ligne"><button class="as-btn" id="as-verifier-maj">${T('as.verifier_maj')}</button></div><div id="as-maj"></div>${zoneTravail('mise_a_jour')}</div>
    <div class="as-carte"><h3>${T('as.desinstaller_titre')}</h3><p>${T('as.desinstaller_aide')}</p>
      <label class="as-choix"><input type="checkbox" id="as-suppr-modeles"> ${T('as.suppr_modeles')}</label>
      <label class="as-choix"><input type="checkbox" id="as-suppr-secrets"> ${T('as.suppr_secrets')}</label>
      <div class="as-ligne"><button class="as-btn danger" id="as-recap">${T('as.voir_recap')}</button></div><div id="as-zone-recap"></div></div>`,
};

function cle(fichier, variable) {
  return `<div class="as-champ">${T('as.cle_' + fichier.replace(/[^a-z]/g, '_'))}
    <span class="as-saisie"><input type="password" data-cle="${fichier}" data-variable="${variable}" autocomplete="off">
    <button class="as-btn petit" data-enregistrer-cle="${fichier}">${T('as.enregistrer_cle')}</button></span>
    <small>${T('as.cle_aide')}</small></div>`;
}

// ---------- comportements de chaque rubrique ----------
const LIENS = {
  vous: (v) => {
    v.querySelector('#as-prenom').oninput = (e) => noter('utilisateur', 'prenom', e.target.value);
    v.querySelector('#as-sortie').oninput = (e) => noter('utilisateur', 'dossier_sortie', e.target.value);
    v.querySelector('#as-parcourir').onclick = async () => {
      const d = await window.pywebview.api.choisir_dossier();
      if (d) { v.querySelector('#as-sortie').value = d; noter('utilisateur', 'dossier_sortie', d); }
    };
    v.querySelector('#as-langue').onchange = async (e) => {
      await A('reglages_enregistrer', { utilisateur: { langue: e.target.value } });
      Object.assign(TEXTES, await window.pywebview.api.textes(e.target.value));
      REG = await A('reglages_lire');
      traduirePage();
      dessiner();
    };
  },

  modele: async (v) => {
    if (!DETECT) { DETECT = await A('detecter'); dessiner(); return; }
    const ni = moteurChoisi() === 'ninfer';
    const p = ni ? DETECT.palier_ninfer : DETECT.palier;
    const zone = v.querySelector('#as-zone-source');
    const dessinerSource = () => {
      const source = v.querySelector('#as-source').value;
      sourceChoisie = source;   // choix d'affichage, pas un reglage : jamais envoye au noyau
      zone.innerHTML = source === 'conseille' && p ? `<div class="as-carte choisie"><h3>${echappe(p.nom)} <span class="as-pastille p-reco">${T('as.recommande')}</span></h3>
          <p>${T('as.telecharger_aide', { v1: echappe(p.depot) })}</p>
          <label class="as-choix"><input type="checkbox" id="as-vision" ${valeurConf('modules', 'vision', true) ? 'checked' : ''}> ${T('as.avec_vision')}</label>
          <div class="as-ligne">${(ni ? DETECT.modele_present_ninfer && String(valeurConf('lanceur', 'ninfer_modele')).endsWith(p.fichier)
                : DETECT.modele_present && String(valeurConf('lanceur', 'modele')).endsWith(p.fichier))
            ? `<span class="as-mono p-local">✓ ${T('as.deja_telecharge')}</span>`
            : `<button class="as-btn principal" id="as-telecharger">${T('as.telecharger')}</button>`}</div>${zoneTravail('modele')}</div>`
        : `<label class="as-champ" for="as-gguf">${T('as.fichier_gguf')}<span class="as-saisie"><input type="text" id="as-gguf" value="${echappe(valeurConf('lanceur', 'modele'))}">
          <button class="as-btn" id="as-choisir-gguf">${T('as.parcourir')}</button></span></label>
          <label class="as-champ" for="as-mmproj">${T('as.fichier_mmproj')}<input type="text" id="as-mmproj" value="${echappe(valeurConf('lanceur', 'mmproj'))}"></label>`;
      const tel = zone.querySelector('#as-telecharger');
      if (tel) tel.onclick = async () => {
        tel.disabled = true;
        const vision = zone.querySelector('#as-vision').checked;
        noter('modules', 'vision', vision);
        await A('telecharger_modele', p.id, vision);
      };
      const gguf = zone.querySelector('#as-gguf');
      if (gguf) {
        gguf.oninput = (e) => noter('lanceur', 'modele', e.target.value);
        zone.querySelector('#as-mmproj').oninput = (e) => noter('lanceur', 'mmproj', e.target.value);
        zone.querySelector('#as-choisir-gguf').onclick = async () => {
          const f = await window.pywebview.api.choisir_fichier_gguf();
          if (f) { gguf.value = f; noter('lanceur', 'modele', f); }
        };
      }
    };
    v.querySelector('#as-source').onchange = dessinerSource;
    const choixMoteur = v.querySelector('#as-choix-moteur');
    if (choixMoteur) {
      if (!valeurConf('lanceur', 'moteur', '')) noter('lanceur', 'moteur', choixMoteur.value);
      choixMoteur.onchange = async () => {
        noter('lanceur', 'moteur', choixMoteur.value);
        if (choixMoteur.value === 'ninfer') noter('lanceur', 'carte_principale', String(DETECT.carte_ninfer));
        await enregistrer();
        sourceChoisie = null;
        dessiner();
      };
    }
    dessinerSource();
    const carte = v.querySelector('#as-carte');
    if (carte.value !== '' && valeurConf('lanceur', 'carte_principale', '') === '') noter('lanceur', 'carte_principale', carte.value);
    carte.onchange = (e) => noter('lanceur', 'carte_principale', e.target.value);
    v.querySelector('#as-contexte').onchange = (e) => noter('lanceur', 'contexte', Number(e.target.value));
    v.querySelector('#as-moteur').onclick = async (e) => {
      const r = await A('verifier_pilote', moteurChoisi());
      v.querySelector('#as-pilote').innerHTML = echappe(r.message) + (r.lien ? ` <span class="as-mono">${echappe(r.lien)}</span>` : '');
      if (!r.ok) return;
      e.target.disabled = true;
      await A('telecharger_moteur', moteurChoisi());
    };
    const test = v.querySelector('#as-tester-modele');
    if (test) test.onclick = async () => {
      const zoneTest = v.querySelector('#as-test-modele');
      zoneTest.textContent = T('as.test_en_cours');
      const r = await A('tester_modele');
      zoneTest.textContent = r.ok ? T('as.test_resultat', { v1: r.reponse, v2: String(r.vitesse).replace('.', T('as.separateur_decimal')), v3: r.duree }) : r.message;
    };
    [['#as-exe', 'llama_server'], ['#as-exe-ninfer', 'ninfer_serveur'], ['#as-port', 'port'], ['#as-repartition', 'cartes'],
     ['#as-reserve', 'ninfer_reserve'], ['#as-reserve-go', 'ninfer_reserve_go']].forEach(([s, c]) => {
      const e = v.querySelector(s);
      if (e) e.oninput = () => noter('lanceur', c, ['port', 'ninfer_reserve_go'].includes(c) ? Number(e.value) : e.value);
    });
    const opts = v.querySelector('#as-options');
    if (opts) opts.oninput = () => noter('lanceur', 'options_supplementaires', opts.value.split(/\s+/).filter(Boolean));
  },

  autonomie: (v) => {
    v.querySelectorAll('[name="as-niveau"]').forEach((r) => r.onchange = () => {
      noter('autorisations', 'mode', r.value);
      v.querySelectorAll('.as-choix').forEach((c) => c.classList.toggle('choisie', c.contains(r)));
    });
    const propositions = v.querySelector('#as-propositions');
    if (propositions) propositions.onchange = () => noter('llm', 'propositions', propositions.checked);
  },

  modules: async (v) => {
    v.querySelectorAll('[data-module]').forEach((c) => c.onchange = () => {
      noter('modules', c.dataset.module, c.checked);
      if (MODULES_DOCKER.includes(c.dataset.module)) dessinerDocker(v);
      if (c.dataset.module === 'n8n') dessinerN8n(v);
    });
    dessinerDocker(v); dessinerN8n(v);
    lierCles(v);
    if (!DETECT) DETECT = await A('detecter');
    // voix de la langue choisie
    const voix = await A('voix_disponibles', REG.langue);
    const choixVoix = v.querySelector('#as-voix');
    const actuelle = valeurConf('voix', 'nom');
    choixVoix.innerHTML = Object.entries(voix).map(([id, nom]) => `<option value="${id}" ${id === actuelle ? 'selected' : ''}>${echappe(nom)}</option>`).join('');
    noter('voix', 'nom', choixVoix.value);
    choixVoix.onchange = () => noter('voix', 'nom', choixVoix.value);
    v.querySelector('#as-tester-voix').onclick = async () => {
      const mp3 = await A('tester_voix', choixVoix.value, T('as.phrase_test_voix'));
      new Audio(`data:audio/mpeg;base64,${mp3}`).play();
    };
    // dictee : toutes les cartes, choix automatique du modele Whisper selon la memoire
    const carteDictee = v.querySelector('#as-carte-dictee');
    const choisie = valeurConf('lanceur', 'carte_principale', '');
    const principale = DETECT.cartes.find((c) => choisie !== '' && String(c.index) === String(choisie)) || DETECT.principale;
    const palierModele = moteurChoisi() === 'ninfer' ? DETECT.palier_ninfer : DETECT.palier;
    let choix = principale && palierModele ? await A('choisir_dictee', principale, palierModele, DETECT.cartes)
      : { carte: 'cpu', modele: 'small', explication: T('as.dictee_processeur') };
    carteDictee.innerHTML = DETECT.cartes.map((c) => `<option value="${c.uuid}" ${c.uuid === choix.carte ? 'selected' : ''}>${echappe(c.nom)}</option>`).join('')
      + `<option value="cpu" ${choix.carte === 'cpu' ? 'selected' : ''}>${T('as.processeur')}</option>`;
    v.querySelector('#as-dictee-choix').textContent = choix.explication;
    carteDictee.onchange = () => { choix = { ...choix, carte: carteDictee.value, modele: carteDictee.value === 'cpu' ? 'small' : choix.modele }; noter('dictee', 'carte', choix.carte); noter('dictee', 'modele', choix.modele); };
    noter('dictee', 'carte', choix.carte); noter('dictee', 'modele', choix.modele);
    lierComposants(v, { dictee: () => ({ choix }) });
    v.querySelector('#as-tester-dictee').onclick = async () => {
      const z = v.querySelector('#as-test-dictee');
      z.textContent = T('as.parlez_maintenant');
      const r = await A('tester_dictee', 4);
      z.textContent = r.ok ? `✓ « ${r.texte} »` : `✕ ${r.texte}`;
    };
  },

  admin: async (v) => {
    lierComposants(v);
    const e = await A('etat_admin');
    v.querySelector('#as-etat-admin').innerHTML = `<div class="as-ligne as-mono">
      <span class="${e.sante ? 'p-local' : 'as-gris'}">${T('as.composant_sante')} : ${e.sante ? T('as.installe') : T('as.non_installe')}</span>
      <span class="${e.reparation ? 'p-local' : 'as-gris'}">${T('as.composant_reparation')} : ${e.reparation ? T('as.installe') : T('as.non_installe')}</span></div>
      ${e.dernier_refus_integrite ? `<div class="as-alerte rouge">${T('as.integrite_bloque', { v1: echappe(e.dernier_refus_integrite) })}</div>` : ''}`;
    const r = v.querySelector('#as-reparer');
    if (r) r.onclick = async () => { const res = await A('lancer_admin', 'installer_sante.ps1', true); r.insertAdjacentHTML('afterend', ` <span class="as-mono">${echappe(res.message)}</span>`); };
  },

  cles: async (v) => {
    lierCles(v);
    const liste = await A('cles_enregistrees');
    v.querySelector('#as-liste-cles').innerHTML = liste.length ? liste.map((c) => `✓ ${echappe(c.nom)} — ${T('as.enregistree_le', { v1: echappe(c.date) })}`).join('<br>') : T('as.aucune_cle');
  },

  donnees: async (v) => {
    const souvenirs = await A('donnees_souvenirs');
    const zone = v.querySelector('#as-souvenirs');
    zone.innerHTML = souvenirs.length ? souvenirs.map((s) => `<div class="as-souvenir"><span>[${s.id}] ${echappe(s.texte)}</span>
      <button class="as-btn petit danger" data-oublier="${s.id}">${T('as.effacer')}</button></div>`).join('') : T('as.carnet_vide');
    zone.querySelectorAll('[data-oublier]').forEach((b) => b.onclick = () => confirmer(b, T('as.confirmer_oublier'), () => A('donnees_oublier', b.dataset.oublier)));
    const lier = (id, texte, fn) => { const b = v.querySelector(id); b.onclick = () => confirmer(b, texte, () => A(fn)); };
    lier('#as-oublier-tout', T('as.confirmer_oublier_tout'), 'donnees_oublier_tout');
    lier('#as-vider-historique', T('as.confirmer_vider_historique'), 'donnees_vider_conversations');
    lier('#as-vider-journal', T('as.confirmer_vider_journal'), 'donnees_vider_journal');
  },

  avance: (v) => {
    // l'assistant relit la configuration actuelle (valeurConf) : seules les valeurs changees sont enregistrees
    v.querySelector('#as-relancer-assistant').onclick = () => { sourceChoisie = null; DETECT = null; ouvrirAssistant(); };
    v.querySelector('#as-verifier-maj').onclick = async () => {
      const r = await A('verifier_mises_a_jour'), zone = v.querySelector('#as-maj');
      if (!r.ok) { zone.innerHTML = `<div class="as-alerte">${echappe(r.message)}</div>`; return; }
      if (!r.nouvelle) { zone.innerHTML = `<div class="as-alerte vert">${T('as.a_jour', { v1: echappe(r.actuelle) })}</div>`; return; }
      zone.innerHTML = `<div class="as-alerte info">${T('as.nouvelle_version', { v1: echappe(r.disponible), v2: echappe(r.actuelle) })}</div>
        <div class="as-notes as-mono">${echappe(r.notes)}</div><p class="as-gris">${T('as.maj_garde')}</p>
        <div class="as-ligne"><button class="as-btn principal" id="as-installer-maj">${T('as.installer_maj')}</button></div>`;
      const b = zone.querySelector('#as-installer-maj');
      b.onclick = () => confirmer(b, T('as.confirmer_maj'), () => A('installer_mise_a_jour', r.archive));
    };
    v.querySelector('#as-recap').onclick = async () => {
      const m = v.querySelector('#as-suppr-modeles').checked, s = v.querySelector('#as-suppr-secrets').checked;
      const liste = await A('recapitulatif_desinstallation', m, s);
      const zone = v.querySelector('#as-zone-recap');
      zone.innerHTML = `<div class="as-alerte rouge">${T('as.recap_titre')}<ul>${liste.map((x) => `<li class="as-mono">${echappe(x)}</li>`).join('')}</ul>${T('as.recap_fin')}</div>
        <div class="as-ligne"><button class="as-btn danger" id="as-desinstaller">🛡 ${T('as.desinstaller_bouton')}</button></div>`;
      const b = zone.querySelector('#as-desinstaller');
      b.onclick = () => confirmer(b, T('as.confirmer_desinstaller'), () => A('desinstaller', m, s));
    };
  },
};

function lierCles(racine) {
  racine.querySelectorAll('[data-enregistrer-cle]').forEach((b) => b.onclick = async () => {
    const champ = racine.querySelector(`[data-cle="${b.dataset.enregistrerCle}"]`);
    if (!champ.value.trim()) return;
    const contenu = champ.dataset.variable ? `${champ.dataset.variable}=${champ.value.trim()}\n` : champ.value.trim();
    const r = await A('enregistrer_cle', b.dataset.enregistrerCle, contenu);
    champ.value = '';
    b.textContent = r.ok ? T('as.cle_enregistree') : T('as.erreur');
  });
}

// ---------- entree : bouton Reglages, et assistant au premier lancement ----------
// Le bouton est pose tout de suite (il n'a pas besoin de Python) : il ne depend plus de l'evenement pywebviewready,
// qui peut avoir eu lieu avant le chargement de ce fichier. En-tete du volet Agents (a gauche) ; jamais dans
// .cyber-header-module, fond place DERRIERE le tableau de bord et insensible aux clics (test du 21/11/2026).
(function poserBoutonReglages() {
  if (document.getElementById('bouton-reglages')) return;
  const bouton = document.createElement('button');
  bouton.id = 'bouton-reglages';
  bouton.className = 'as-btn petit';
  bouton.textContent = '⚙ ' + T('as.reglages');
  bouton.onclick = () => { if (window.pywebview?.api) ouvrirReglages(); };
  const place = document.querySelector('.dashboard-left .zone-header');
  if (place) bouton.classList.add('dans-en-tete');
  (place || document.body).appendChild(bouton);
})();

let assistantDemarre = false;
async function demarrerAssistant() {
  if (assistantDemarre || !window.pywebview?.api) return;
  assistantDemarre = true;
  const r = await A('reglages_lire');
  if (r.reprise) {   // redemarrage demande par l'installation de Docker : on reprend a la meme etape
    await A('effacer_reprise');
    if (r.reprise.mode === 'reglages') ouvrirReglages(r.reprise.etape); else ouvrirAssistant(r.reprise.etape);
  } else if (!r.config.premier_lancement_fait) ouvrirAssistant();
}
window.addEventListener('pywebviewready', demarrerAssistant);
demarrerAssistant();   // si pywebview etait deja pret avant le chargement de ce fichier
