# 📖 Documentation pédagogique — Outil EMI Expert v4.4

> Ce document explique **chaque section du code** de l'outil EMI, de manière accessible
> à des collègues non-développeurs. L'objectif est de comprendre ce que fait chaque partie,
> pourquoi elle existe, et comment la modifier si besoin.
>
> **Changements en v4.1** : ajout d'une section "Pour aller plus loin" dans l'onglet
> Méthode, qui renvoie vers le Kit Esprit Critique (Les RochDur) — voir Partie 9.
>
> **Changements en v4.2** : migration du modèle rapide `llama-3.1-8b-instant`
> (déprécié par Groq le 16 août 2026) vers `openai/gpt-oss-20b`.
>
> **Changements en v4.3** : migration du modèle complet `llama-3.3-70b-versatile`
> vers `openai/gpt-oss-120b`.
>
> **Changements en v4.4** : mode élève, champ « Où avez-vous vu cette affirmation ? »,
> chronomètre d'analyse, export HTML imprimable en PDF, VERA dans l'onglet Méthode,
> Hive Detect (nouveau lien direct) et Pangram dans l'onglet Image — voir les
> Parties 5, 6, 7, 8, 9 et 10. **Corrections** : réponse de l'IA toujours en français
> (Partie 5) et recherches des boutons de sources par mots-clés (Partie 8).

---

## 🗺️ Vue d'ensemble de l'architecture

L'outil est un **fichier Python unique** (`app.py`) qui s'exécute avec Streamlit.
Il se découpe en 6 grandes parties :

```
1. IMPORTS          → les bibliothèques dont on a besoin
2. CONFIGURATION    → les sources et les modèles IA
3. HELPERS          → les petites fonctions utilitaires
4. TAVILY           → la recherche web en temps réel
5. ANALYSE IA       → l'interrogation de Groq
6. INTERFACE        → tout ce que l'utilisateur voit
```

Streamlit fonctionne ainsi : à chaque interaction de l'utilisateur (clic, saisie),
Python **relit tout le fichier de haut en bas** et reconstruit l'interface.
C'est pourquoi l'ordre du code est important.

---

## PARTIE 1 — Imports (lignes 1 à 20)

```python
"""
Outil EMI Expert — Version 4.2
...
"""
```
> Le texte entre triple guillemets est une **docstring** : une description du fichier,
> ignorée par Python mais lisible par les humains. Bonne pratique pour documenter.

```python
import re
```
> `re` = **expressions régulières**. Permet de chercher et remplacer des motifs dans
> du texte. On s'en sert pour supprimer les URLs que l'IA génère malgré l'interdiction.

```python
import json
import io
```
> `json` : format d'échange de données (non utilisé directement ici mais utile pour
> des évolutions futures). `io` : manipulation de fichiers en mémoire.

```python
from datetime import datetime
```
> Importe la gestion des dates. On s'en sert pour afficher "Nous sommes le 26 juin 2026"
> dans le prompt envoyé à l'IA.

```python
import streamlit as st
```
> **Streamlit** est le framework qui crée l'interface web. Chaque `st.quelquechose()`
> affiche un élément à l'écran (bouton, texte, champ de saisie…).
> `as st` est un alias pour écrire `st.` au lieu de `streamlit.`.

```python
from groq import Groq
```
> Importe le client officiel de **Groq**, le service qui héberge les modèles IA.
> Sans cette ligne, impossible d'interroger l'IA.

```python
try:
    from tavily import TavilyClient
    TAVILY_AVAILABLE = True
except ImportError:
    TAVILY_AVAILABLE = False
```
> **Bloc try/except** = "essaie, et si ça échoue, fais autre chose".
> Si le package `tavily-python` est installé → `TAVILY_AVAILABLE = True`.
> S'il est absent → `TAVILY_AVAILABLE = False` et l'outil continue sans planter.
> C'est ce qu'on appelle une **dégradation gracieuse** : l'outil reste utilisable
> même sans Tavily.

---

## PARTIE 2 — Configuration (lignes 22 à 80)

### Le dictionnaire SOURCES

```python
SOURCES = {
    "Fact-checking": {
        "AFP Factuel": "https://factuel.afp.com/?query=",
        ...
    },
    ...
}
```
> Un **dictionnaire Python** (`{}`) associe des clés à des valeurs.
> Ici : chaque domaine (clé) contient lui-même un dictionnaire de sources (nom → URL de base).
>
> L'URL de base se termine toujours par `?query=` ou `?q=` : c'est le paramètre de recherche
> du site. L'outil collera automatiquement l'affirmation de l'utilisateur à la suite.
>
> **Pour ajouter une source** : il suffit d'ajouter une ligne dans le bon domaine :
> ```python
> "Mon Site": "https://monsite.fr/recherche?q=",
> ```

### Les modèles IA

```python
MODEL_SIMPLE = "openai/gpt-oss-20b"
MODEL_FULL   = "openai/gpt-oss-120b"
COMPLEXITY_THRESHOLD = 12
```
> Deux modèles sont disponibles sur Groq gratuitement :
> - **GPT OSS 20B** (`openai/gpt-oss-20b`) : très rapide (1 000 tokens/s), pour les
>   questions courtes. Remplace `llama-3.1-8b-instant`, déprécié par Groq en août 2026.
> - **GPT OSS 120B** (`openai/gpt-oss-120b`) : modèle puissant (équivalent o4-mini), pour
>   les raisonnements complexes. Remplace `llama-3.3-70b-versatile`, déprécié en août 2026.
>
> `COMPLEXITY_THRESHOLD = 12` : si l'affirmation dépasse 12 mots, on utilise le GPT OSS 120B.
> Ce seuil est modifiable selon vos besoins.

---

## PARTIE 3 — Fonctions utilitaires / Helpers (lignes 83 à 133)

### choose_model()

```python
def choose_model(query: str) -> str:
    word_count = len(query.split())
    return MODEL_FULL if word_count >= COMPLEXITY_THRESHOLD else MODEL_SIMPLE
```
> `query.split()` découpe la phrase en liste de mots (`["Brigitte", "Macron", "est"]`).
> `len()` compte les éléments. Si ≥ 12 mots → GPT OSS 120B, sinon → GPT OSS 20B.
> La notation `A if condition else B` est un raccourci Python pour "si… sinon…".

### strip_urls()

```python
def strip_urls(text: str) -> str:
    text = re.sub(r'^\s*[-*•]\s*https?://\S+.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'https?://\S+', '*(lien supprimé — voir boutons)*', text)
    text = re.sub(r'\b[\w\-]+\.(fr|com|org|net|gouv|eu|info|io)\b', '*(domaine supprimé)*', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()
```
> Malgré l'interdiction dans le prompt, l'IA génère parfois des URLs.
> Cette fonction est un **filet de sécurité** qui nettoie le texte avant affichage.
>
> Chaque `re.sub(motif, remplacement, texte)` cherche le motif et remplace par le texte :
> - Ligne 1 : supprime les lignes de liste avec une URL (`* https://...`)
> - Ligne 2 : remplace les URLs restantes par un message explicatif
> - Ligne 3 : supprime les noms de domaine nus (`elysee.fr`, `wikipedia.org`)
> - Ligne 4 : nettoie les lignes vides en trop (max 2 retours à la ligne consécutifs)

### extract_verdict()

```python
def extract_verdict(analysis: str) -> str:
    t = re.sub(r'\*+', '', analysis.upper())
    t = re.sub(r'\[VERDICT\]', 'VERDICT', t)
    match = re.search(r'VERDICT\s*[:\-]\s*(VRAI|FAUX|INCERTAIN)', t)
    if match:
        return match.group(1)
    for label in ["FAUX", "VRAI", "INCERTAIN"]:
        if f"[{label}]" in t:
            return label
    return ""
```
> L'IA peut écrire le verdict de plusieurs façons : `[VERDICT] : FAUX`,
> `**VERDICT : FAUX**`, `[FAUX]`… Cette fonction gère toutes ces variantes.
>
> - `analysis.upper()` : met tout en majuscules pour ne pas rater "faux" vs "FAUX"
> - `re.sub(r'\*+', '', ...)` : supprime le markdown gras (`**`)
> - `re.sub(r'\[VERDICT\]', 'VERDICT', ...)` : normalise `[VERDICT]` → `VERDICT`
> - `re.search(...)` : cherche le motif "VERDICT : MOT"
> - `match.group(1)` : récupère le premier groupe capturé, ici VRAI/FAUX/INCERTAIN
> - La boucle `for` est un fallback si le premier pattern n'a rien trouvé

### verdict_color()

```python
def verdict_color(verdict: str) -> str:
    return {"VRAI": "#43a047", "FAUX": "#e53935"}.get(verdict, "#fb8c00")
```
> Renvoie un code couleur HTML selon le verdict :
> - VRAI → vert (`#43a047`)
> - FAUX → rouge (`#e53935`)
> - Tout autre cas (INCERTAIN, vide) → orange (`#fb8c00`)
>
> `.get(clé, valeur_par_défaut)` : cherche la clé dans le dictionnaire,
> retourne la valeur par défaut si elle n'existe pas.

### reset_session()

```python
def reset_session():
    for key in ["user_input", "cat", "analysis", "step", "web_context", "model_used"]:
        st.session_state.pop(key, None)
```
> Streamlit garde en mémoire les données entre les interactions via `st.session_state`
> (un dictionnaire persistant). Cette fonction efface proprement toutes les données
> de l'analyse précédente avant d'en lancer une nouvelle.
> `.pop(key, None)` : supprime la clé si elle existe, ne fait rien sinon.

### detect_lang()

```python
def detect_lang(text: str) -> str:
    fr_markers = ['est', 'les', 'des', 'que', 'une', 'pour', 'dans', 'pas', 'sur', 'avec']
    words = text.lower().split()
    fr_score = sum(1 for w in words if w in fr_markers)
    return "fr" if fr_score >= 2 else "en" if len(words) > 0 else "fr"
```
> Détecte si l'affirmation est en français ou en anglais, sans API externe.
> Méthode simple : compte les mots français très courants ("est", "les", "des"…).
> Si 2 ou plus sont trouvés → français. Sinon → anglais.
> Le résultat est transmis à l'IA pour qu'elle réponde dans la même langue.

---

## PARTIE 4 — Tavily / Recherche web (lignes 136 à 166)

```python
def fetch_web_context(query: str) -> tuple[str, list[dict]]:
```
> Cette fonction retourne un **tuple** : deux valeurs à la fois.
> - Premier élément : un texte résumant ce que Tavily a trouvé sur le web
> - Deuxième élément : la liste des sources (titre + URL + score de pertinence)

```python
    if not TAVILY_AVAILABLE:
        return "", []
    tavily_key = st.secrets.get("TAVILY_API_KEY", "")
    if not tavily_key:
        return "", []
```
> Double vérification : package installé ET clé API présente.
> Si l'une des deux manque, on retourne vide sans erreur.
> `st.secrets` lit les clés depuis le fichier `secrets.toml` de Streamlit.

```python
    try:
        client = TavilyClient(api_key=tavily_key)
        resp = client.search(
            query=query,
            search_depth="basic",
            max_results=5,
            include_answer=True,
        )
```
> Crée un client Tavily et lance une recherche :
> - `search_depth="basic"` : recherche rapide (économise le quota)
> - `max_results=5` : 5 résultats maximum
> - `include_answer=True` : demande à Tavily de générer un résumé en plus des liens

```python
        answer = resp.get("answer", "") or ""
        sources = [
            {"title": r.get("title", ""), "url": r.get("url", ""), "score": r.get("score", 0)}
            for r in resp.get("results", [])
            if r.get("url")
        ]
        return answer, sources
    except Exception as e:
        return f"[Tavily indisponible : {e}]", []
```
> Extrait le résumé (`answer`) et construit la liste de sources.
> La **list comprehension** `[... for r in ... if ...]` est un raccourci Python
> pour construire une liste en filtrant : ici, on garde seulement les résultats avec une URL.
> Le `except` attrape toute erreur réseau ou API sans faire planter l'outil.

---

## PARTIE 5 — Analyse IA / Groq (lignes 169 à 240)

```python
def get_expert_analysis(query: str, web_context: str = "", lang: str = "fr") -> tuple[str, str]:
```
> Trois paramètres :
> - `query` : l'affirmation à analyser
> - `web_context` : le résumé Tavily (vide par défaut si Tavily inactif)
> - `lang` : la langue détectée ("fr" par défaut)
>
> Retourne (texte de l'analyse, nom du modèle utilisé).

```python
    client = Groq(api_key=st.secrets["GROQ_API_KEY"])
    current_date = datetime.now().strftime("%d %B %Y")
    model = choose_model(query)
```
> Crée le client Groq, récupère la date du jour formatée ("26 juin 2026"),
> et choisit le modèle selon la complexité.

```python
    system_prompt = f"""
Nous sommes le {current_date}. Tu es un expert EMI...
CONTRAINTES ABSOLUES :
1. INTERDICTION TOTALE de générer des URLs...
...
STRUCTURE OBLIGATOIRE :
[VERDICT] : VRAI / FAUX / INCERTAIN
1. Faits observés
2. Biais et signaux d'alerte
3. Méthodologie de vérification
4. Limites de cette analyse
"""
```
> Le **system prompt** est l'instruction permanente donnée à l'IA avant chaque échange.
> C'est ici qu'on définit son rôle, ses contraintes et la structure de sa réponse.
> C'est la partie la plus importante à modifier si vous voulez changer le comportement de l'IA.

```python
    completion = client.chat.completions.create(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": query},
        ],
        model=model,
        temperature=0.15,
        max_tokens=900,
    )
    return completion.choices[0].message.content, model
```
> Envoie la requête à Groq avec deux messages :
> - `"system"` : les instructions permanentes
> - `"user"` : l'affirmation de l'utilisateur
>
> Paramètres importants :
> - `temperature=0.15` : proche de 0 = réponses factuelles et reproductibles ;
>   proche de 1 = réponses créatives et variées. Pour du fact-checking, on veut 0.
> - `max_tokens=900` : limite la longueur de la réponse (économise le quota).
>
> `.choices[0].message.content` : récupère le texte de la première (et unique) réponse.

### Correction v4.4 : la réponse est toujours en français

> **Le problème** : `detect_lang()` ne compte que 10 petits mots français (« les », « des »,
> « pour »…). Une phrase courte comme « L'arrestation du neveu d'Emmanuel Macron au Burkina
> Faso » n'en contient aucun : elle était prise pour de l'anglais et l'IA recevait la consigne
> `Answer in English`.
> **La correction** : la consigne est maintenant toujours « réponds obligatoirement en français »,
> répétée dans le message de l'utilisateur. En filet de sécurité, si la réponse reste en anglais,
> elle est traduite une fois automatiquement (un appel Groq supplémentaire, rare).

---

## PARTIE 6 — Historique et export (lignes 243 à 270)

### add_to_history()

```python
def add_to_history(query, cat, verdict, analysis, model):
    if "history" not in st.session_state:
        st.session_state.history = []
    st.session_state.history.append({
        "ts": datetime.now().strftime("%H:%M"),
        ...
    })
```
> À chaque analyse, on ajoute un enregistrement dans `st.session_state.history`
> (une liste de dictionnaires). L'heure (`ts`) permet de retrouver l'ordre des analyses.
> Cette liste persiste pendant toute la session mais disparaît à la fermeture du navigateur.

### export_history_txt()

```python
def export_history_txt() -> str:
    lines = [f"=== ATELIER EMI — Export {datetime.now().strftime('%d/%m/%Y %H:%M')} ===\n"]
    for i, h in enumerate(st.session_state.get("history", []), 1):
        ...
    return "\n".join(lines)
```
> Construit un fichier texte à partir de l'historique.
> `enumerate(..., 1)` : parcourt la liste en numérotant à partir de 1.
> `"\n".join(lines)` : assemble toutes les lignes séparées par des retours à la ligne.

### export_bilan_html() — nouveau en v4.4

```python
def export_bilan_html(query, source, verdict, user_bilan, analysis) -> str:
    ...
    return f"""<!DOCTYPE html> ... """
```
> Construit une page HTML mise en forme (affirmation, source, verdict, bilan de l'élève,
> analyse de l'IA). Streamlit ne sait pas fabriquer un vrai PDF sans bibliothèque
> supplémentaire : on télécharge donc un fichier `.html` que l'on ouvre dans le
> navigateur, puis **Fichier → Imprimer → Enregistrer en PDF**. Aucune installation
> en plus, rien à ajouter dans `requirements.txt`.
> Le bloc `@media print` règle les marges pour l'impression.

---

## PARTIE 7 — Interface / Sidebar (lignes 273 à 330)

```python
st.set_page_config(page_title="Outil EMI Expert", layout="wide", page_icon="🛡️")
```
> Configure la page Streamlit : titre dans l'onglet du navigateur,
> layout "wide" = utilise toute la largeur de l'écran, icône dans l'onglet.
> **Doit être la première commande Streamlit du fichier.**

```python
with st.sidebar:
    mode_animateur = st.toggle("🎓 Mode animateur", value=False, help="...")
```
> `with st.sidebar:` : tout ce qui est dans ce bloc apparaît dans la barre latérale gauche.
> `st.toggle()` : interrupteur on/off. `value=False` = désactivé par défaut.

```python
    mode_eleve = st.toggle("🎒 Mode élève", value=False, help="...")
    if not mode_eleve:
        ...  # statut Tavily affiché uniquement hors mode élève
```
> **Nouveau en v4.4.** Le mode élève masque les informations techniques : statut de
> Tavily dans la sidebar, bloc « Modèle sélectionné » et nom du modèle utilisé sous le
> résultat. Il simplifie l'écran pour les élèves sans changer l'analyse elle-même.

```python
    st.caption("v4.4 · Groq + Tavily · EMI")
```
> Affiche la version en bas de la sidebar. À incrémenter à chaque mise à jour majeure.

```python
    st.download_button(
        "📥 Exporter la session (.txt)",
        data=export_txt.encode("utf-8"),
        file_name=f"atelier_emi_{datetime.now().strftime('%Y%m%d_%H%M')}.txt",
        mime="text/plain",
    )
```
> Crée un bouton de téléchargement. `.encode("utf-8")` convertit le texte en bytes
> (format nécessaire pour le téléchargement). `mime="text/plain"` indique au navigateur
> que c'est un fichier texte.

---

## PARTIE 8 — Onglet 1 : Analyser un texte (lignes 333 à 512)

```python
tab1, tab2, tab3 = st.tabs(["✍️ Vérifier un Texte", "🖼️ Vérifier une Image", "ℹ️ Méthode"])
```
> Crée 3 onglets et les assigne à 3 variables.
> Tout ce qui suit `with tab1:` s'affiche dans le premier onglet, etc.

```python
col_form, col_info = st.columns([3, 1])
```
> Divise l'espace en 2 colonnes. `[3, 1]` = proportions : la première fait 3/4 de largeur,
> la seconde 1/4. Permet d'afficher le formulaire et l'info modèle côte à côte.

```python
source_affirmation = st.selectbox("📍 Où avez-vous vu cette affirmation ?",
    ["— Non précisé —", "WhatsApp / SMS", "Facebook", "Instagram", "TikTok", ...])
```
> **Nouveau en v4.4.** Menu déroulant facultatif. La réponse est conservée dans
> `st.session_state["source_affirmation"]` et ajoutée au fichier `.txt` et au bilan HTML.
> **Pour modifier la liste** : éditer les choix entre crochets.

```python
t_start = time.time()
analysis_raw, model_used = get_expert_analysis(...)
t_elapsed = time.time() - t_start
```
> **Nouveau en v4.4 (chronomètre).** Mesure la durée réelle de l'appel à l'IA et l'affiche
> sous le résultat (« Analyse générée en 3.2 s »). En mode élève, la phrase ajoute qu'un
> journaliste prendrait bien plus de temps : de quoi lancer une discussion sur la
> rapidité de l'IA face au temps de la vérification.

```python
label = "GPT OSS 120B — Analyse complète" if m == MODEL_FULL else "GPT OSS 20B — Analyse rapide"
```
> Affiche à l'utilisateur quel modèle sera utilisé selon la longueur de l'affirmation.
> Mis à jour en v4.3 pour refléter les nouveaux noms de modèles.

```python
    lang = detect_lang(user_input)
    web_context, web_sources = fetch_web_context(user_input)
    analysis_raw, model_used = get_expert_analysis(user_input, web_context, lang)
    analysis = strip_urls(analysis_raw)
    verdict = extract_verdict(analysis)
    add_to_history(user_input, cat_selection, verdict, analysis, model_used)
```
> La **chaîne de traitement** complète, dans l'ordre :
> 1. Détecte la langue
> 2. Cherche des faits sur le web (Tavily)
> 3. Interroge l'IA (Groq) avec le contexte web
> 4. Nettoie les URLs générées malgré l'interdiction
> 5. Extrait le verdict
> 6. Sauvegarde dans l'historique

```python
    st.markdown(
        f"""<div style="background:{color}20;border-left:6px solid {color};...">
        Verdict IA : {verdict or "NON DÉTERMINÉ"}
        </div>""",
        unsafe_allow_html=True,
    )
```
> Affiche le bandeau coloré avec du HTML/CSS inline.
> `{color}20` : le `20` à la fin d'un code couleur hexadécimal définit la transparence
> (20 en hexadécimal = ~12% d'opacité). Effet "fond très léger de la même couleur".

### Correction v4.4 : recherches par mots-clés (`extract_keywords()`)

```python
kw = st.text_input("🔎 Mots-clés utilisés pour les recherches (modifiables)", key="kw_input")
encoded_kw = quote_plus(kw)
```
> **Le problème** : les boutons de sources recevaient la phrase entière, sans encoder les
> apostrophes ni les accents. Les sites de vérification cherchent **tous** les mots à la fois :
> une phrase entière ne renvoie presque jamais de résultat.
> **La correction** : `extract_keywords()` garde 3 à 5 mots utiles (noms propres, sigles,
> nombres, puis mots les plus longs) et supprime les mots vides. Exemple :
> « L'arrestation du neveu d'Emmanuel Macron au Burkina Faso » devient
> « arrestation neveu Emmanuel Macron Burkina Faso ». L'utilisateur peut **modifier** ces
> mots-clés dans le champ avant de cliquer. `quote_plus()` encode correctement les caractères
> spéciaux. Les moteurs généralistes (DuckDuckGo, Qwant, Brave) reçoivent la phrase entière.
> **Sites de la catégorie « Fact-checking »** (AFP Factuel, Le Monde Décodeurs, CheckNews,
> Les Surligneurs) : leur moteur de recherche interne ne répondait pas à un simple lien. Les
> boutons lancent donc une recherche **Brave** limitée au site (`site:domaine`) — testée sur CheckNews
> et Les Surligneurs, alors que Google n'indexait pas bien l'article récent de Libération —, définie dans le
> dictionnaire `SITE_FILTER` (en haut du fichier). Pour ajouter un site : une ligne
> `"Nom du bouton": "domaine.fr"`.
> `SITE_FILTER` couvre AFP Factuel, Le Monde Décodeurs, CheckNews, Les Surligneurs, Hoaxbuster,
> Les observateurs et Vrai ou faux (France info). Les autres boutons gardent leur adresse
> d'origine : les mots-clés ne sont ajoutés qu'aux adresses qui finissent par `=` ou `?`
> (adresses de recherche) ; une page d'accueil est ouverte telle quelle.
> **Recherche groupée en premier** : le bouton « ⭐ Recherche groupée dans les sites de vérification
> (recommandée en premier) » lance une seule recherche Google (`site:` reliés par `OR`, onglet Web) ;
> la liste est dans `FACT_SITES`. Les noms des vérificateurs interrogés sont affichés sous le bouton.
> **Boutons « site par site »** : affichés sur **une seule ligne défilante** (horizontalement, y compris
> sur smartphone), avec le nom complet. Ce sont des liens HTML stylisés (classe CSS `.src-row`) et non
> des `st.link_button` : ils s'ouvrent dans un nouvel onglet.
> Légende affichée : « Aucun résultat sur un site ne prouve rien : il n'a peut-être pas traité le sujet. »
> (une absence d'article n'est pas une preuve : exemple pédagogique avec l'affirmation sur le neveu de
> Macron, traitée seulement par Les Surligneurs).

---

## PARTIE 9 — Onglet 3 : Méthode + Ressources complémentaires

L'onglet 3 contient les 4 principes pédagogiques de l'atelier, le tableau
récapitulatif de l'architecture technique (mis à jour en v4.3), et la section
"Pour aller plus loin" vers le Kit Esprit Critique.

### Tableau architecture (mis à jour v4.3)

```python
| **Groq** (GPT OSS 20B)    | Analyse rapide (requêtes courtes)   | ✅ |
| **Groq** (GPT OSS 120B)  | Analyse complète (requêtes longues) | ✅ |
| **Tavily**                 | Recherche web temps réel            | ✅ |
```
> Remplace `llama-3.1-8b-instant` par `GPT OSS 20B` (v4.2) et `llama-3.3-70b-versatile` par `GPT OSS 120B` (v4.3).

### Section "Pour aller plus loin : Kit Esprit Critique"

```python
st.markdown("### 🧠 Pour aller plus loin : Kit Esprit Critique")
```
> Trois applications mises en avant (biais cognitifs, hiérarchie des preuves, sophismes)
> + un bouton pleine largeur vers le kit complet (15 applications).
>
> **Pour modifier les applications suggérées** : changer les blocs `with c1/c2/c3:`
> avec d'autres applications disponibles sur kit-esprit-critique.vercel.app.

### Section « VERA — Vérification par WhatsApp ou téléphone » (nouveau en v4.4)

```python
c1.link_button("💬 Contacter VERA sur WhatsApp", "https://wa.me/33974991295")
c2.link_button("🌐 Site de VERA (askvera.org)", "https://www.askvera.org")
```
> VERA (ONG LaRéponse.Tech) est un service de vérification accessible par WhatsApp ou
> téléphone, sans application à installer. Ce n'est pas une source de recherche
> (pas d'adresse paramétrable) : elle est donc présentée comme ressource
> complémentaire, à la suite du Kit Esprit Critique. **Vérifiez le numéro et le
> lien sur askvera.org avant l'atelier** : un numéro peut changer.

---

## PARTIE 10 — Onglet 2 : Image

La méthode **TRACE** est affichée sous forme de tableau Markdown.
Les outils sont organisés en 3 groupes :
- Recherche inversée (retrouver l'origine d'une image)
- Métadonnées EXIF (date, GPS de la prise de vue)
- Détection de contenu généré par IA : AI or Not, **Hive Detect** (`hivedetect.ai`,
  nouveau lien direct en v4.4, remplace l'ancienne adresse hivemoderation.com) et
  **Pangram** (ajouté en v4.4)

Tous sont de simples `link_button()` vers des services externes gratuits.
> Les détecteurs donnent un **indice, jamais une preuve** : à croiser avec la recherche
> d'image inversée et les sources.

---

## PARTIE 11 — Mode Animateur

```python
if mode_animateur:
    for i, h in enumerate(history, 1):
        with st.expander(f"#{i} · {h['ts']} · **{h['verdict'] or '?'}** — {h['query'][:60]}", ...):
            st.markdown(h["analysis"])
```
> S'affiche **en dehors des onglets**, en bas de page, uniquement si le toggle
> "Mode animateur" est activé dans la sidebar.
>
> `h['query'][:60]` : affiche les 60 premiers caractères de l'affirmation
> pour que le titre de l'accordéon reste lisible.

---

## 🔧 Guide de modification rapide

| Je veux… | Je modifie… |
|----------|-------------|
| Ajouter une source | Le dictionnaire `SOURCES`, ligne ~25 |
| Changer le seuil modèle simple/complet | `COMPLEXITY_THRESHOLD`, ligne 80 |
| Modifier les instructions de l'IA | Le `system_prompt` dans `get_expert_analysis()` |
| Ajouter un verdict possible | `extract_verdict()` et `verdict_color()` |
| Changer les couleurs des verdicts | `verdict_color()` |
| Limiter la longueur des réponses IA | `max_tokens=900` dans `get_expert_analysis()` |
| Rendre l'IA plus créative/moins factuelle | `temperature=0.15` (augmenter vers 0.5) |
| Ajouter un onglet | `st.tabs([..., "Nouvel onglet"])` et `with tab4:` |
| Changer les ressources externes suggérées | Fin de l'onglet 3 (`with tab3:`), section "Pour aller plus loin" |
| Changer le modèle rapide | `MODEL_SIMPLE` en haut du fichier |
| Modifier la liste « Où avez-vous vu… » | `source_affirmation = st.selectbox(...)` dans l'onglet 1 |
| Ajouter un détecteur d'IA | Onglet 2, groupe « Détecter une image IA générée » (ajouter une colonne et un `link_button`) |
| Changer le contact VERA | Fin de l'onglet 3, section « VERA » |

---

## 📦 Les services externes utilisés

| Service | Rôle | Limite gratuite | Clé dans secrets.toml |
|---------|------|-----------------|----------------------|
| **Streamlit Cloud** | Hébergement de l'app | Illimité (public) | — |
| **Groq** (GPT OSS 20B) | Modèle IA rapide | 1 000 req/jour | `GROQ_API_KEY` |
| **Groq** (GPT OSS 120B) | Modèle IA complet | 1 000 req/jour | `GROQ_API_KEY` |
| **Tavily** | Recherche web temps réel | 1 000 req/mois | `TAVILY_API_KEY` |
| **Kit Esprit Critique** | Ressources pédagogiques (lien externe, pas d'API) | Gratuit, sans clé | — |
| **UptimeRobot** | Maintien en activité de l'app (ping toutes les 30 min) | Gratuit (50 moniteurs) | — |

---

## 💤 Éviter la mise en veille de l'app (UptimeRobot)

Streamlit Cloud met automatiquement en veille les applications gratuites qui ne reçoivent
**aucune visite pendant 7 jours**. L'app se "réveille" au premier visiteur, mais cela prend
30 à 60 secondes. Pour éviter cela, on utilise **UptimeRobot**, un service gratuit qui "pinge"
l'app régulièrement.

### Mise en place (5 minutes)

1. Créez un compte gratuit sur [uptimerobot.com](https://uptimerobot.com)
2. Cliquez sur **"+ Add New Monitor"**
3. Remplissez :
   - **Monitor Type** : HTTP(s)
   - **Friendly Name** : `EMI Factchecker` (ou ce que vous voulez)
   - **URL** : l'adresse de votre app Streamlit (ex. `https://votre-app.streamlit.app`)
   - **Monitoring Interval** : **30 minutes**
4. Cliquez sur **"Create Monitor"**

C'est tout. UptimeRobot visitera votre app toutes les 30 minutes, ce qui suffit à la maintenir
active indéfiniment.

> **Astuce** : Dans le champ URL, vous pouvez aussi mettre votre adresse e-mail pour recevoir
> une alerte si l'app devient inaccessible.

---

*Documentation générée avec Claude (Anthropic) — Mai 2026, mise à jour v4.3 — Août 2026 — UptimeRobot ajouté Octobre 2026 — v4.4 Décembre 2026*
