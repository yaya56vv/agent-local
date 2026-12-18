# Agent Local - demarrage en un clic.
# Lit noyau\config.json (ecrit par l'assistant de premier lancement et la page Reglages), lance si besoin le modele
# (llama.cpp ou ninfer), la dictee et Docker selon les modules choisis, puis ouvre la fenetre.
# Regle : ce lanceur n'arrete JAMAIS un programme qu'il n'a pas lance lui-meme (numero note dans donnees\moteur.pid).

param([switch]$AttendreFermeture)   # relance depuis la fenetre (assistant, Reglages) : attendre qu'elle se ferme
$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot 'outils\langue.ps1')
. (Join-Path $PSScriptRoot 'outils\docker.ps1')
$installation = $PSScriptRoot
$noyau = Join-Path $installation 'noyau'
$donnees = Join-Path $noyau 'donnees'
$python = Join-Path $noyau '.venv\Scripts\python.exe'
$pythonw = Join-Path $noyau '.venv\Scripts\pythonw.exe'
New-Item -ItemType Directory -Force $donnees | Out-Null

function Developper([string]$texte) {
    if (-not $texte) { return '' }
    $texte = $texte.Replace('{INSTALLATION}', $installation).Replace('{NOYAU}', $noyau).Replace('{DONNEES}', $donnees)
    [Environment]::ExpandEnvironmentVariables($texte)
}
function Ok($t) { Write-Host "  $(T 'lanceur.ok') $t" -ForegroundColor Green }
function Attention($t) { Write-Host "  $(T 'lanceur.attention') $t" -ForegroundColor Yellow }

Write-Host ''
Write-Host "  $(T 'lanceur.bandeau')" -ForegroundColor Cyan
Write-Host '  ----------------------------------------'

$null = Charger-Langue (Join-Path $installation 'langues') ''
if (-not (Test-Path $python)) {
    Write-Host "  $(T 'lanceur.erreur') $(T 'lanceur.non_installe')" -ForegroundColor Red
    Read-Host "  $(T 'lanceur.entree_fermer')"; exit 1
}

# 1. La fenetre est-elle deja ouverte ?
if ($AttendreFermeture) {
    for ($i = 0; $i -lt 30; $i++) {
        if (-not (Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" | Where-Object { $_.CommandLine -like "*$noyau*app.py*" })) { break }
        Start-Sleep -Milliseconds 500
    }
}
$dejaOuverte = Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*$noyau*app.py*" }
if ($dejaOuverte) {
    Attention (T 'lanceur.deja_ouvert')
    Start-Sleep -Seconds 4; exit
}

$fichierConfig = Join-Path $noyau 'config.json'
if (-not (Test-Path $fichierConfig)) { $fichierConfig = Join-Path $noyau 'config.example.json' }
$config = Get-Content $fichierConfig -Raw -Encoding UTF8 | ConvertFrom-Json
$null = Charger-Langue (Join-Path $installation 'langues') $config.utilisateur.langue
$Host.UI.RawUI.WindowTitle = T 'lanceur.titre'
$modules = $config.modules
$lanceur = $config.lanceur

# 2. La dictee (Whisper) : avant le modele, pour qu'elle prenne sa place sur la carte graphique.
if ($config.premier_lancement_fait -and $modules.dictee) {
    $serveurDictee = Join-Path $installation 'modules\dictee\stt_server.py'
    $pythonDictee = Developper $config.dictee.python
    $enCours = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*$serveurDictee*" }
    if ($enCours) { Ok (T 'lanceur.dictee_tourne') }
    elseif ((Test-Path $serveurDictee) -and (Test-Path $pythonDictee)) {
        $env:DICTEE_MODELE = $config.dictee.modele; $env:DICTEE_CARTE = $config.dictee.carte; $env:DICTEE_LANGUE = $config.dictee.langue
        Start-Process -FilePath ($pythonDictee -replace 'python\.exe$', 'pythonw.exe') -ArgumentList "`"$serveurDictee`"" `
            -WorkingDirectory (Split-Path $serveurDictee)
        Ok (T 'lanceur.dictee_lancee')
    } else { Attention (T 'lanceur.dictee_absente') }
}

# 3. Le modele (llama.cpp ou ninfer)
# Deux moteurs possibles depuis la version 1.1.0 : llama.cpp (toutes les cartes NVIDIA) ou ninfer (RTX 3090). La
# commande de chacun est dans noyau\moteurs.py ; ce lanceur ne fait qu'attendre et afficher.
function Modele-Pret($port) {
    try { (Invoke-RestMethod "http://127.0.0.1:$port/v1/models" -TimeoutSec 3).data.Count -gt 0 } catch { $false }
}
if ($config.premier_lancement_fait) {
    Push-Location $noyau
    $etat = & $python moteurs.py etat | ConvertFrom-Json
    $port = [string]$etat.port
    if ($etat.notre -and $etat.pret) {
        Ok (T 'lanceur.modele_tourne' @{ port = $port })
    } elseif (-not $etat.notre -and $etat.pret) {
        Attention (T 'lanceur.port_occupe' @{ port = $port })
        $choix = Read-Host "  $(T 'lanceur.port_choix')"
        if ($choix -notmatch "^[$(T 'lanceur.reponse_oui')]") { Pop-Location; exit 1 }
    } elseif (-not $etat.installe) {
        Attention (T 'lanceur.moteur_introuvable')
    } else {
        # le moteur choisi, puis l'autre moteur installe s'il ne demarre pas (ninfer -> llama.cpp, ou l'inverse)
        function Demarrer-Moteur($nom) {
            $idMoteur = [int](& $python moteurs.py demarrer $nom)
            $p = Get-Process -Id $idMoteur -ErrorAction SilentlyContinue
            for ($i = 1; $i -le 100; $i++) {
                Start-Sleep -Seconds 3
                if (-not $p -or $p.HasExited) { return $false }
                if (Modele-Pret $port) { return $true }
                if ($i % 5 -eq 0) { Write-Host "    ... $($i * 3) s" }
            }
            return $false
        }
        Write-Host "  $(T 'lanceur.chargement_modele' @{ nom = "$(Split-Path -Leaf $etat.modele) - $($etat.nom)" })"
        $pret = Demarrer-Moteur $etat.moteur
        if (-not $pret -and $etat.repli) {
            & $python -c "import moteurs; moteurs.arreter()"   # le notre seulement
            Start-Sleep -Seconds 3   # le temps que la carte rende sa memoire
            Attention (T 'lanceur.repli_moteur' @{ premier = $etat.nom; nom = $etat.nom_repli })
            $pret = Demarrer-Moteur $etat.repli
        }
        if ($pret) { Ok (T 'lanceur.modele_pret') }
        else {
            Write-Host "  $(T 'lanceur.erreur') $(T 'lanceur.modele_echec')" -ForegroundColor Red
            Get-Content $etat.journal -Tail 15 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    $_" }
            Write-Host "  $(T 'lanceur.modele_causes')"
            & $python -c "import moteurs; moteurs.arreter()"   # le notre seulement
            Read-Host "  $(T 'lanceur.ouvrir_quand_meme')"
        }
    }
    Pop-Location
}

# 4. Docker Desktop et conteneurs : seulement si un module qui en a besoin est active (recherche web, messagerie, n8n).
#    Docker n'est jamais lance pour un compte hors du groupe docker-users (il planterait et proposerait de tout effacer).
$modulesDocker = @($MODULES_DOCKER | Where-Object { $modules.$_ })
if ($config.premier_lancement_fait -and $modulesDocker) {
    if (Docker-Repond) { Ok (T 'lanceur.docker_tourne') }
    elseif (-not (Docker-Installe)) { Attention (T 'lanceur.docker_introuvable') }
    elseif (-not (Verifier-GroupeDocker $installation $config.utilisateur.langue)) { Attention (T 'docker.sans_docker') }
    else {
        Write-Host "  $(T 'lanceur.docker_lancement')"
        if (Demarrer-Docker) { Ok (T 'lanceur.docker_pret') } else { Attention (T 'lanceur.docker_pas_pret') }
    }
    if (Docker-Repond) {
        foreach ($ligne in (Demarrer-Conteneurs $donnees $modulesDocker)) {
            $m, $e = $ligne -split '=', 2
            if ($e -eq 'ok') { Ok (T 'lanceur.conteneur_pret' @{ v1 = (T "as.module_$m") }) }
            elseif ($e -eq 'occupe') { Ok (T 'lanceur.conteneur_occupe' @{ v1 = (T "as.module_$m") }) }
            else { Attention (T 'lanceur.conteneur_echec' @{ v1 = (T "as.module_$m") }) }
        }
    }
}

# 5. La fenetre
Write-Host "  $(T 'lanceur.ouverture')"
Start-Process -FilePath $pythonw -ArgumentList 'app.py' -WorkingDirectory $noyau `
    -RedirectStandardError (Join-Path $donnees 'app_erreurs.log') -RedirectStandardOutput (Join-Path $donnees 'app_sortie.log')
Ok (T 'lanceur.parti')
Start-Sleep -Seconds 3
