"""
Outil EMI Expert — Version 4.4
Nouveautés : mode élève, champ source de l'affirmation, export PDF bilan,
VERA dans l'onglet Méthode, chronomètre pendant l'analyse, Pangram + Hive Detect.
"""

import re
import json
import io
import time
import html as _html
from urllib.parse import quote_plus
from datetime import datetime

import streamlit as st
from groq import Groq

# ── Tavily (optionnel : si la clé est absente, on dégrade gracieusement) ──
try:
    from tavily import TavilyClient
    TAVILY_AVAILABLE = True
except ImportError:
    TAVILY_AVAILABLE = False

# ===========================================================================
# CONFIGURATION DES SOURCES
# ===========================================================================
SOURCES = {
    "Fact-checking": {
        "AFP Factuel": "https://factuel.afp.com/fact-checking-search-results?search_api_fulltext=",
        "Les Surligneurs": "https://www.lessurligneurs.eu/?s=",
        "The conversation": "https://theconversation.com/fr/search?q=",
        "CheckNews (Libé)": "https://www.liberation.fr/checknews/",
        "Hoaxbuster": "https://www.hoaxbuster.com/search/results",
        "Les observateurs": "https://observers.france24.com/fr/tag/intox/",
        "Vrai ou faux (France info)": "https://www.franceinfo.fr/vrai-ou-fake",
        "La vérification (Le figaro)": "https://www.lefigaro.fr/dossier/la-verification/",
        "Le Monde Décodeurs": "https://www.lemonde.fr/les-decodeurs/",
        "Snopes": "https://www.snopes.com/",
    },
    "Médias, Réseaux Sociaux & Culture": {
        "Arcom (Régulation)": "https://www.arcom.fr/",
        "Le Monde Culture": "https://www.lemonde.fr/culture/",
    },
    "Sport": {
        "Le Monde Sport": "https://www.lemonde.fr/sport/",
        "L'Équipe": "https://www.lequipe.fr/",
    },
    "Environnement & Planète": {
        "Le Monde Planète": "https://www.lemonde.fr/planete/",
        "Météo-France": "https://meteofrance.com/",
        "Our World in Data": "https://ourworldindata.org/",
    },
    "Société, Laïcité & Genre": {
        "Vie Publique": "https://www.vie-publique.fr/recherche?q=",
        "HCE (Genre/Égalité)": "https://www.haut-conseil-egalite.gouv.fr/",
        "Défenseur des Droits": "https://www.defenseurdesdroits.fr/",
    },
    "Santé": {
        "Le Monde Sciences": "https://www.lemonde.fr/sciences/",
        "INSERM": "https://www.inserm.fr/?s=",
        "OMS": "https://www.who.int/fr/home/search-results?indexCatalogue=genericsearchindex1&q=",
        "Vidal (médicaments)": "https://www.vidal.fr/recherche.html?query=",
    },
    "Éducation & École": {
        "Le Monde Éducation": "https://www.lemonde.fr/education/",
        "Ministère Éd.": "https://www.education.gouv.fr/",
    },
    "Politique & Institutions": {
        "Le Monde Politique": "https://www.lemonde.fr/politique/",
        "Vie Publique": "https://www.vie-publique.fr/recherche?q=",
        "Sénat": "https://www.senat.fr/",
        "Légifrance": "https://www.legifrance.gouv.fr/search/all?tab_selection=all&query=",
        "Ministère de l'Agriculture": "https://agriculture.gouv.fr/",
    },
    "Économie & Emploi": {
        "Le Monde Éco": "https://www.lemonde.fr/economie/",
        "INSEE": "https://www.insee.fr/fr/accueil",
        "Banque de France": "https://www.banque-france.fr/",
        "Agreste (Stats Agricoles)": "https://agreste.agriculture.gouv.fr/",
    },
    "International": {
        "Le Monde International": "https://www.lemonde.fr/international/",
        "ONU Info": "https://news.un.org/fr/",
        "BBC Afrique": "https://www.bbc.com/afrique",
    },
}

# Sites de vérification : leur moteur de recherche interne ne répond pas fiablement à un lien
# (formats d'adresse variables, recherche gérée par JavaScript). On les interroge donc via
# une recherche Brave limitée au site (« site: »). Clé = nom du bouton dans SOURCES.
SITE_FILTER = {
    "AFP Factuel": "factuel.afp.com",
    "Le Monde Décodeurs": "lemonde.fr/les-decodeurs",
    "CheckNews (Libé)": "liberation.fr/checknews",
    "Les Surligneurs": "lessurligneurs.eu",
    "Hoaxbuster": "hoaxbuster.com",
    "Les observateurs": "observers.france24.com",
    "Vrai ou faux (France info)": "franceinfo.fr/vrai-ou-fake",
}


# Mots-clés courts → modèle léger ; questions complexes → modèle lourd
MODEL_SIMPLE = "openai/gpt-oss-20b"
MODEL_FULL   = "openai/gpt-oss-120b"
COMPLEXITY_THRESHOLD = 12  # nombre de mots au-delà duquel on passe au 70b


# ===========================================================================
# HELPERS
# ===========================================================================

def choose_model(query: str) -> str:
    """Sélectionne le modèle selon la complexité estimée de la requête."""
    word_count = len(query.split())
    return MODEL_FULL if word_count >= COMPLEXITY_THRESHOLD else MODEL_SIMPLE


def strip_urls(text: str) -> str:
    """Supprime toutes les URLs / domaines nus générés malgré le prompt."""
    text = re.sub(r'^\s*[-*•]\s*https?://\S+.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'https?://\S+', '*(lien supprimé — voir boutons)*', text)
    text = re.sub(
        r'\b[\w\-]+\.(fr|com|org|net|gouv|eu|info|io)\b',
        '*(domaine supprimé)*',
        text,
    )
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def extract_verdict(analysis: str) -> str:
    """Extrait VRAI / FAUX / INCERTAIN quelle que soit la mise en forme du LLM."""
    t = re.sub(r'\*+', '', analysis.upper())
    t = re.sub(r'\[VERDICT\]', 'VERDICT', t)
    match = re.search(r'VERDICT\s*[:\-]\s*(VRAI|FAUX|INCERTAIN)', t)
    if match:
        return match.group(1)
    for label in ["FAUX", "VRAI", "INCERTAIN"]:
        if f"[{label}]" in t:
            return label
    return ""


def verdict_color(verdict: str) -> str:
    return {"VRAI": "#43a047", "FAUX": "#e53935"}.get(verdict, "#fb8c00")


def reset_session():
    for key in ["user_input", "cat", "analysis", "step", "web_context", "model_used"]:
        st.session_state.pop(key, None)


_STOP_FR = set("""le la les l un une des du de d au aux ce cet cette ces et ou où mais donc or ni car que qui quoi dont
ne pas plus en dans sur sous avec sans pour par il elle ils elles on je tu nous vous se sa son ses leur leurs est sont
été être a ont avait fait très aussi comme si y mon ma mes ton ta tes notre votre entre vers chez selon après avant
depuis cela ça c qu s n m t j""".split())


def extract_keywords(query: str, max_words: int = 5) -> str:
    """
    Réduit une phrase à 3-5 mots utiles pour les moteurs de recherche des sites
    de vérification (qui cherchent TOUS les mots : une phrase entière ne renvoie rien).
    Priorité aux noms propres, sigles et nombres, puis aux mots les plus longs.
    """
    tokens = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]+", query.replace("\u2019", "'"))
    cands, seen = [], set()
    for i, tok in enumerate(tokens):
        low = tok.lower()
        if low in _STOP_FR or low in seen:
            continue
        if not (len(tok) >= 3 or (len(tok) >= 2 and (tok.isupper() or tok.isdigit()))):
            continue
        seen.add(low)
        proper = (tok[0].isupper() and i > 0) or tok.isupper() or tok.isdigit()
        cands.append((i, tok, 2 if proper else 1))
    best = sorted(cands, key=lambda c: (-c[2], -len(c[1]), c[0]))[:max_words]
    return " ".join(tok for _, tok, _ in sorted(best, key=lambda c: c[0]))


def detect_lang(text: str) -> str:
    """Détection heuristique très légère FR / EN / autre."""
    fr_markers = ['est', 'les', 'des', 'que', 'une', 'pour', 'dans', 'pas', 'sur', 'avec']
    words = text.lower().split()
    fr_score = sum(1 for w in words if w in fr_markers)
    return "fr" if fr_score >= 2 else "en" if len(words) > 0 else "fr"


# ===========================================================================
# TAVILY — RECHERCHE WEB TEMPS RÉEL
# ===========================================================================

def fetch_web_context(query: str) -> tuple[str, list[dict]]:
    """
    Interroge Tavily pour obtenir des faits récents.
    Retourne (résumé_texte, liste_sources).
    """
    if not TAVILY_AVAILABLE:
        return "", []
    tavily_key = st.secrets.get("TAVILY_API_KEY", "")
    if not tavily_key:
        return "", []
    try:
        client = TavilyClient(api_key=tavily_key)
        resp = client.search(
            query=query,
            search_depth="basic",
            max_results=5,
            include_answer=True,
        )
        answer = resp.get("answer", "") or ""
        sources = [
            {"title": r.get("title", ""), "url": r.get("url", ""), "score": r.get("score", 0)}
            for r in resp.get("results", [])
            if r.get("url")
        ]
        return answer, sources
    except Exception as e:
        return f"[Tavily indisponible : {e}]", []


# ===========================================================================
# ANALYSE IA
# ===========================================================================

def get_expert_analysis(query: str, web_context: str = "", lang: str = "fr") -> tuple[str, str]:
    """
    Interroge Groq et retourne (analyse_brute, modèle_utilisé).
    """
    client = Groq(api_key=st.secrets["GROQ_API_KEY"])
    current_date = datetime.now().strftime("%d %B %Y")
    model = choose_model(query)

    # L'outil s'adresse à un public francophone : la réponse est TOUJOURS en français,
    # même si l'affirmation ou le contexte web sont en anglais. (detect_lang ne sert plus
    # à choisir la langue : il prenait pour de l'anglais toute phrase française courte.)
    lang_instruction = (
        "LANGUE : réponds OBLIGATOIREMENT et UNIQUEMENT en français, quelle que soit la langue "
        "de l'affirmation ou du contexte web. Ne réponds jamais en anglais."
    )

    web_block = ""
    if web_context:
        web_block = f"""
CONTEXTE WEB RÉCUPÉRÉ EN TEMPS RÉEL (source : Tavily) :
---
{web_context}
---
Utilise ces informations factuelles pour enrichir ton analyse.
Ne mentionne pas Tavily dans ta réponse — présente les faits directement.
"""

    system_prompt = f"""
Nous sommes le {current_date}. Tu es un expert en Éducation aux Médias et à l'Information (EMI).
Tu adoptes la rigueur méthodologique des journalistes des 'Décodeurs' du Monde.
{lang_instruction}

{web_block}

CONTRAINTES ABSOLUES :
1. INTERDICTION TOTALE de générer des URLs, liens, ou noms de domaine
   (même sous forme de texte brut). Cite les sources par leur NOM uniquement.
   Les liens sont gérés par l'interface.
2. Si tu n'es pas certain d'un fait, dis-le explicitement.
3. Pour un événement des 48 dernières heures sans contexte web fourni,
   signale que tu n'as pas accès aux flux en temps réel.
4. Ton rôle est MÉTHODOLOGIQUE : structurer le raisonnement, pas remplacer la vérification.

STRUCTURE OBLIGATOIRE (exactement ces 4 blocs, dans cet ordre) :

[VERDICT] : VRAI / FAUX / INCERTAIN

1. Faits observés
(Max 5 lignes. Faits établis uniquement, sans opinion.)

2. Biais et signaux d'alerte
(Rhétoriques, omissions, cadrages suspects dans la formulation.)

3. Méthodologie de vérification
(Comment un journaliste vérifierait concrètement. Pédagogique.)

4. Limites de cette analyse
(Ce que tu ne peux pas vérifier et pourquoi. Sois honnête.)
"""

    completion = client.chat.completions.create(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Affirmation à analyser (réponds en français) : {query}"},
        ],
        model=model,
        temperature=0.15,
        max_tokens=900,
    )
    text = completion.choices[0].message.content or ""

    # Filet de sécurité : si malgré tout la réponse est en anglais, on la fait traduire une fois.
    if text and detect_lang(text) == "en":
        try:
            fix = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": (
                        "Traduis fidèlement ce texte en français. Conserve exactement la structure, "
                        "les numéros et la ligne « [VERDICT] : VRAI / FAUX / INCERTAIN » "
                        "(ces trois mots restent en français, en majuscules). N'ajoute rien."
                    )},
                    {"role": "user", "content": text},
                ],
                model=model,
                temperature=0,
                max_tokens=900,
            )
            text = fix.choices[0].message.content or text
        except Exception:
            pass  # on garde la réponse d'origine plutôt que de bloquer l'utilisateur
    return text, model


# ===========================================================================
# HISTORIQUE DE SESSION
# ===========================================================================

def add_to_history(query: str, cat: str, verdict: str, analysis: str, model: str):
    if "history" not in st.session_state:
        st.session_state.history = []
    st.session_state.history.append({
        "ts": datetime.now().strftime("%H:%M"),
        "query": query,
        "cat": cat,
        "verdict": verdict,
        "analysis": analysis,
        "model": model,
    })


def export_bilan_html(query: str, source: str, verdict: str, user_bilan: str, analysis: str) -> str:
    """Génère un bilan HTML prêt à imprimer / sauvegarder en PDF via le navigateur."""
    query, source, user_bilan, analysis = (_html.escape(str(x)) for x in (query, source, user_bilan, analysis))
    color_map = {"VRAI": "#43a047", "FAUX": "#e53935", "INCERTAIN": "#fb8c00"}
    color = color_map.get(verdict, "#888888")
    date_str = datetime.now().strftime("%d/%m/%Y %H:%M")
    source_line = f"<p><strong>Source :</strong> {source}</p>" if source != _html.escape("— Non précisé —") else ""
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<title>Bilan EMI — {date_str}</title>
<style>
  body {{ font-family: Arial, sans-serif; max-width: 800px; margin: 40px auto; color: #222; }}
  h1 {{ color: #1a3a5c; border-bottom: 2px solid #2e86de; padding-bottom: 8px; }}
  .verdict {{ background: {color}20; border-left: 6px solid {color}; padding: 12px 18px;
              border-radius: 8px; font-size: 1.3rem; font-weight: bold; color: {color}; margin: 20px 0; }}
  .section {{ background: #f5f5f5; border-radius: 8px; padding: 16px; margin: 16px 0; }}
  .section h3 {{ margin-top: 0; color: #1565c0; }}
  .ia {{ background: {color}12; border-left: 5px solid {color}; }}
  .ia h3 {{ color: {color}; }}
  pre {{ white-space: pre-wrap; font-family: Arial, sans-serif; font-size: 0.92rem; }}
  .footer {{ font-size: 0.8rem; color: #888; text-align: center; margin-top: 40px; }}
  @media print {{ body {{ margin: 20px; }} }}
</style></head><body>
<h1>🛡️ Bilan d'analyse EMI</h1>
<p><strong>Date :</strong> {date_str}</p>
<p><strong>Affirmation analysée :</strong> {query}</p>
{source_line}
<div class="verdict">Verdict IA : {verdict or "NON DÉTERMINÉ"}</div>
<div class="section"><h3>👤 Votre bilan</h3><pre>{user_bilan}</pre></div>
<div class="section ia"><h3>🤖 Analyse méthodologique (IA)</h3><pre>{analysis}</pre></div>
<p style="color:#e53935;font-size:0.9rem;">⚠️ Cette analyse IA est un guide méthodologique, pas une vérité absolue.
Croisez toujours avec les sources institutionnelles.</p>
<div class="footer">Outil EMI Expert v4.4 · Groq + Tavily</div>
</body></html>"""


def export_history_txt() -> str:
    """Génère un export texte de l'historique."""
    lines = [f"=== ATELIER EMI — Export {datetime.now().strftime('%d/%m/%Y %H:%M')} ===\n"]
    for i, h in enumerate(st.session_state.get("history", []), 1):
        lines.append(f"\n── Analyse #{i} ({h['ts']}) ──")
        lines.append(f"Domaine : {h['cat']}")
        lines.append(f"Affirmation : {h['query']}")
        lines.append(f"Verdict : {h['verdict'] or 'NON DÉTERMINÉ'}")
        lines.append(f"Modèle : {h['model']}")
        lines.append(f"\n{h['analysis']}\n")
    return "\n".join(lines)


# ===========================================================================
# INTERFACE
# ===========================================================================
st.set_page_config(page_title="Outil EMI Expert", layout="wide", page_icon="🛡️")

# ── Barre latérale ──────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## ⚙️ Paramètres")

    # Mode animateur / Mode élève
    mode_animateur = st.toggle("🎓 Mode animateur", value=False,
        help="Affiche l'historique complet de toutes les analyses en bas de page.")
    mode_eleve = st.toggle("🎒 Mode élève", value=False,
        help="Masque les informations techniques (modèle IA, quotas) pour simplifier l'interface.")

    # Tavily status (masqué en mode élève)
    tavily_key = st.secrets.get("TAVILY_API_KEY", "")
    if not mode_eleve:
        if TAVILY_AVAILABLE and tavily_key:
            st.success("🌐 Recherche web : **activée** (Tavily)")
        else:
            st.warning("🌐 Recherche web : **désactivée**\nAjoutez `TAVILY_API_KEY` dans vos secrets Streamlit pour activer.")

    st.markdown("---")

    # Historique sidebar
    st.markdown("### 📋 Analyses de la session")
    history = st.session_state.get("history", [])
    if not history:
        st.caption("Aucune analyse pour l'instant.")
    else:
        for i, h in enumerate(history, 1):
            color = verdict_color(h["verdict"])
            st.markdown(
                f"**#{i}** `{h['ts']}` "
                f"<span style='color:{color};font-weight:700'>{h['verdict'] or '?'}</span> "
                f"— *{h['query'][:40]}{'…' if len(h['query'])>40 else ''}*",
                unsafe_allow_html=True,
            )
        st.markdown("---")
        export_txt = export_history_txt()
        st.download_button(
            "📥 Exporter la session (.txt)",
            data=export_txt.encode("utf-8"),
            file_name=f"atelier_emi_{datetime.now().strftime('%Y%m%d_%H%M')}.txt",
            mime="text/plain",
        )
        if st.button("🗑️ Effacer l'historique"):
            st.session_state.history = []
            st.rerun()

    st.markdown("---")
    st.caption("v4.4 · Groq + Tavily · EMI")


# ── Titre principal ──────────────────────────────────────────────────────────
st.title("🛡️ Outil d'Analyse Critique — EMI")
st.caption(
    "Vérifiez une affirmation, consultez les sources, rédigez votre bilan, "
    "puis comparez avec l'IA. L'outil entraîne votre jugement, il ne le remplace pas."
)

tab1, tab2, tab3 = st.tabs(["✍️ Vérifier un Texte", "🖼️ Vérifier une Image", "ℹ️ Méthode"])


# ── ONGLET 1 ─────────────────────────────────────────────────────────────────
with tab1:
    st.subheader("✍️ Analyseur Critique")

    col_form, col_info = st.columns([3, 1])

    with col_form:
        cat_selection = st.selectbox("Domaine :", list(SOURCES.keys()))
        user_input = st.text_area(
            "Saisissez ou collez l'affirmation à vérifier :",
            height=100,
            placeholder="Ex : « Les vaccins contiennent des puces électroniques »",
        )
        source_affirmation = st.selectbox(
            "📍 Où avez-vous vu cette affirmation ?",
            ["— Non précisé —", "WhatsApp / SMS", "Facebook", "Instagram", "TikTok",
             "X (Twitter)", "YouTube", "Site web", "Email", "Bouche à oreille", "Autre"],
            help="Optionnel — enrichit l'export de session.",
        )

    with col_info:
        if not mode_eleve:
            st.markdown("##### 🤖 Modèle sélectionné")
            if user_input.strip():
                m = choose_model(user_input)
                label = "GPT OSS 120B — Analyse complète" if m == MODEL_FULL else "GPT OSS 20B — Analyse rapide"
                st.info(label)
            else:
                st.caption("Saisissez une affirmation pour voir le modèle.")
        st.markdown("##### 📊 Session")
        st.metric("Analyses effectuées", len(st.session_state.get("history", [])))

    launch = st.button("🔍 Lancer l'analyse", type="primary")

    if launch:
        if not user_input.strip():
            st.warning("Merci de saisir une affirmation avant de lancer l'analyse.")
        else:
            reset_session()
            lang = detect_lang(user_input)

            # Étape 1 : recherche web Tavily
            web_context = ""
            web_sources = []
            if TAVILY_AVAILABLE and tavily_key:
                with st.spinner("🌐 Recherche web en temps réel…"):
                    web_context, web_sources = fetch_web_context(user_input)

            # Étape 2 : analyse IA + chronomètre
            chrono_placeholder = st.empty()
            t_start = time.time()
            with st.spinner("🤖 Analyse en cours…"):
                try:
                    analysis_raw, model_used = get_expert_analysis(
                        user_input, web_context=web_context, lang=lang
                    )
                    t_elapsed = time.time() - t_start
                    analysis = strip_urls(analysis_raw)
                    verdict = extract_verdict(analysis)
                    add_to_history(user_input, cat_selection, verdict, analysis, model_used)
                    st.session_state.update({
                        "user_input": user_input,
                        "cat": cat_selection,
                        "source_affirmation": source_affirmation,
                        "kw_input": extract_keywords(user_input),
                        "analysis": analysis,
                        "step": 1,
                        "web_context": web_context,
                        "web_sources": web_sources,
                        "model_used": model_used,
                        "t_elapsed": t_elapsed,
                    })
                except Exception as e:
                    st.error(
                        f"❌ Impossible de contacter le service d'analyse : {e}\n\n"
                        "Vérifiez votre clé API ou réessayez. "
                        "Vous pouvez consulter les sources manuellement ci-dessous."
                    )

    # ── Résultats ──
    if st.session_state.get("step") == 1:

        model_used = st.session_state.get("model_used", "")
        t_elapsed = st.session_state.get("t_elapsed", 0)
        if not mode_eleve:
            st.caption(f"Modèle utilisé : `{model_used}` · ⏱️ Analyse générée en {t_elapsed:.1f}s")
        else:
            st.caption(f"⏱️ Analyse générée en {t_elapsed:.1f}s — Un journaliste prendrait plusieurs heures.")

        # Sources web Tavily (si disponibles)
        web_sources = st.session_state.get("web_sources", [])
        if web_sources:
            with st.expander("🌐 Sources web récupérées en temps réel (Tavily)", expanded=False):
                for s in web_sources:
                    score_pct = int(s.get("score", 0) * 100)
                    st.markdown(f"- **{s['title']}** — [Ouvrir]({s['url']}) *(pertinence : {score_pct}%)*")

        st.info(
            "💡 **Astuce Vie Privée** : Faites un **clic-droit** sur les boutons "
            "→ *Ouvrir dans une fenêtre de navigation privée*."
        )

        # Sources institutionnelles
        st.markdown(f"### 🔗 Sources institutionnelles — *{st.session_state.cat}*")
        st.caption(
            "ℹ️ Ces sources fournissent le **cadre légal et institutionnel** du domaine. "
            "Pour fact-checker une affirmation précise, utilisez DuckDuckGo ou Qwant ci-dessous."
        )
        kw = st.text_input(
            "🔎 Mots-clés utilisés pour les recherches (modifiables)",
            key="kw_input",
            help="Les sites de vérification cherchent TOUS les mots : une phrase entière ne renvoie "
                 "souvent rien. 3 à 5 mots-clés (noms propres, sujet) donnent de meilleurs résultats.",
        )
        kw = kw.strip() or extract_keywords(st.session_state.user_input)
        encoded_kw = quote_plus(kw)                              # mots-clés → sites de vérification
        encoded_q = quote_plus(st.session_state.user_input)      # phrase entière → moteurs généralistes
        # Recherche groupée EN PREMIER : une seule requête dans plusieurs sites de vérification
        FACT_SITES = ["factuel.afp.com", "lemonde.fr", "francetvinfo.fr", "franceinfo.fr", "liberation.fr",
                      "lessurligneurs.eu", "observers.france24.com", "20minutes.fr", "tf1info.fr"]
        q_group = quote_plus(kw + " " + " OR ".join(f"site:{d}" for d in FACT_SITES))
        st.link_button(
            "⭐ Recherche groupée dans les sites de vérification (recommandée en premier)",
            f"https://www.google.com/search?q={q_group}&udm=14",
        )
        st.caption("Vérificateurs interrogés : AFP Factuel, Le Monde (Décodeurs), franceinfo (Vrai ou faux), "
                   "Libération (CheckNews), Les Surligneurs, Les Observateurs de France 24, 20 Minutes, TF1 Info.")
        st.markdown("**Ou site par site :**")
        sources_cat = SOURCES[st.session_state.cat]
        chips = []
        for name, base_url in sources_cat.items():
            if name in SITE_FILTER:
                q_site = quote_plus(f"{kw} site:{SITE_FILTER[name]}")
                url = f"https://search.brave.com/search?q={q_site}"
            elif base_url.endswith("=") or base_url.endswith("?"):
                url = f"{base_url}{encoded_kw}"      # adresse de recherche
            else:
                url = base_url                        # page d'accueil : lien tel quel
            chips.append(
                f'<a href="{_html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">'
                f'{_html.escape(name)}</a>'
            )
        st.markdown(
            """<style>
            .src-row{display:flex;flex-wrap:nowrap;gap:8px;overflow-x:auto;padding:4px 2px 10px;
                     -webkit-overflow-scrolling:touch;scrollbar-width:thin;}
            .src-row a{flex:0 0 auto;white-space:nowrap;padding:8px 14px;border:1px solid rgba(128,128,128,.45);
                       border-radius:8px;text-decoration:none;color:inherit;font-size:.9rem;}
            .src-row a:hover{border-color:#ff4b4b;color:#ff4b4b;}
            </style><div class="src-row">""" + "".join(chips) + "</div>",
            unsafe_allow_html=True,
        )
        if any(n in SITE_FILTER for n in sources_cat):
            st.caption("🔎 Ces boutons lancent une recherche (moteur Brave) limitée au site choisi, avec les mots-clés "
                       "ci-dessus. Pas de résultat ? Réduisez les mots-clés à 2 ou 3.")

        st.caption("Aucun résultat sur un site ne prouve rien : il n'a peut-être pas traité le sujet. "
                   "Essayez les autres sources et modifiez les mots-clés (2 ou 3 suffisent).")

        # Moteurs vie privée
        st.markdown("---")
        st.markdown("#### 🌐 Recherche libre (moteurs respectueux de la vie privée)")
        c1, c2, c3 = st.columns(3)
        c1.link_button("DuckDuckGo", f"https://duckduckgo.com/?q={encoded_q}")
        c2.link_button("Qwant", f"https://www.qwant.com/?q={encoded_q}")
        c3.link_button("Brave Search", f"https://search.brave.com/search?q={encoded_q}")

        # Bilan apprenant
        st.markdown("---")
        st.subheader("📝 Votre bilan (avant de voir l'analyse IA)")
        st.caption(
            "Consultez d'abord les sources, puis rédigez votre conclusion. "
            "L'objectif est d'exercer votre jugement *avant* de voir celui de l'IA."
        )
        user_bilan = st.text_area(
            "Votre conclusion :",
            height=120,
            placeholder="Après consultation des sources, je pense que… parce que…",
        )

        if st.button("⚖️ Comparer avec l'analyse experte"):
            if not user_bilan.strip():
                st.warning("Rédigez d'abord votre bilan — c'est l'étape la plus importante !")
            else:
                analysis = st.session_state.analysis
                verdict = extract_verdict(analysis)
                color = verdict_color(verdict)

                clean = re.sub(
                    r'\[?VERDICT\]?\s*[:\-]\s*(VRAI|FAUX|INCERTAIN)\s*',
                    '', analysis, flags=re.IGNORECASE,
                ).strip()
                for label in ["VRAI", "FAUX", "INCERTAIN"]:
                    clean = clean.replace(f"[{label}]", "").replace(f"[{label.lower()}]", "")

                st.markdown(
                    f"""<div style="background:{color}20;border-left:6px solid {color};
                    padding:12px 18px;border-radius:8px;margin-bottom:16px;
                    font-size:1.25rem;font-weight:700;color:{color};">
                    Verdict IA : {verdict or "NON DÉTERMINÉ"}
                    </div>""",
                    unsafe_allow_html=True,
                )

                c1, c2 = st.columns(2)
                c1.markdown(
                    f"""<div style="background:#e3f2fd;padding:16px;border-radius:10px;
                    border-left:5px solid #2196f3;">
                    <h4 style="color:#1565c0;">👤 Votre bilan</h4>
                    <p style="white-space:pre-wrap;">{user_bilan}</p></div>""",
                    unsafe_allow_html=True,
                )
                c2.markdown(
                    f"""<div style="background:{color}12;padding:16px;border-radius:10px;
                    border-left:5px solid {color};">
                    <h4 style="color:{color};">🤖 Analyse méthodologique (IA)</h4>
                    <p style="white-space:pre-wrap;font-size:0.92rem;">{clean.strip()}</p></div>""",
                    unsafe_allow_html=True,
                )

                st.warning(
                    "⚠️ Cette analyse IA est un **guide méthodologique**, pas une vérité absolue. "
                    "Croisez toujours avec les sources institutionnelles consultées ci-dessus."
                )

                export_single = (
                    f"Affirmation : {st.session_state.user_input}\n"
                    f"Source : {st.session_state.get('source_affirmation', '—')}\n"
                    f"Verdict IA : {verdict or 'NON DÉTERMINÉ'}\n"
                    f"Votre bilan : {user_bilan}\n\n"
                    f"--- Analyse IA ---\n{clean.strip()}"
                )
                dl1, dl2 = st.columns(2)
                dl1.download_button(
                    "📥 Télécharger (.txt)",
                    data=export_single.encode("utf-8"),
                    file_name=f"analyse_emi_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
                    mime="text/plain",
                )
                bilan_html = export_bilan_html(
                    st.session_state.user_input,
                    st.session_state.get("source_affirmation", "— Non précisé —"),
                    verdict or "NON DÉTERMINÉ",
                    user_bilan,
                    clean.strip(),
                )
                dl2.download_button(
                    "🖨️ Exporter pour impression (HTML→PDF)",
                    data=bilan_html.encode("utf-8"),
                    file_name=f"bilan_emi_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html",
                    mime="text/html",
                    help="Ouvrez le fichier dans votre navigateur puis Fichier → Imprimer → Enregistrer en PDF",
                )


# ── ONGLET 2 ─────────────────────────────────────────────────────────────────
with tab2:
    st.subheader("🖼️ Vérifier une Image — Méthode TRACE")

    st.markdown("""
Avant de lancer une recherche inversée, posez-vous ces **5 questions** :

| Lettre | Question | Ce que vous cherchez |
|--------|----------|----------------------|
| **T** — Texte | Le texte associé correspond-il à ce qu'on voit réellement ? | Discordances, exagérations |
| **R** — Référence | D'où vient cette image selon celui qui la partage ? | Source primaire vérifiable |
| **A** — Auteur | Qui l'a prise ? Est-ce revendiqué et vérifiable ? | Profil, portfolio, crédits |
| **C** — Contexte | Quand et où a-t-elle été prise à l'origine ? | Date EXIF, géolocalisation |
| **E** — Émotion | Cherche-t-elle à provoquer une réaction forte ? | Peur, indignation, choc |
""")

    st.markdown("---")
    st.markdown("#### 🔎 Recherche inversée d'image")
    st.caption("Glissez-déposez l'image ou collez son URL dans chaque outil.")
    c1, c2, c3, c4 = st.columns(4)
    c1.link_button("🔍 Google Lens", "https://lens.google.com/")
    c2.link_button("🔍 TinEye", "https://tineye.com/")
    c3.link_button("🔍 Bing Visual", "https://www.bing.com/visualsearch/")
    c4.link_button("🔍 InVID / WeVerify", "https://www.invid-project.eu/tools-and-services/invid-verification-plugin/")

    st.markdown("---")
    st.markdown("#### 📅 Analyser les métadonnées")
    c1, c2, c3 = st.columns(3)
    c1.link_button("ExifData (date/GPS)", "https://exifdata.com/")
    c2.link_button("FotoForensics", "https://fotoforensics.com/")
    c3.link_button("Fake Image Detector", "https://www.fakeimagedetector.com/")

    st.markdown("---")
    st.markdown("#### 🤖 Détecter une image IA générée")
    c1, c2, c3 = st.columns(3)
    c1.link_button("AI or Not", "https://www.aiornot.com/")
    c2.link_button("Hive Detect", "https://hivedetect.ai/")
    c3.link_button("Pangram", "https://www.pangram.com/")

    st.info(
        "💡 **Rappel** : une image peut être authentique mais utilisée hors contexte. "
        "La recherche inversée confirme l'image, pas le récit qui l'accompagne."
    )


# ── ONGLET 3 ─────────────────────────────────────────────────────────────────
with tab3:
    st.subheader("ℹ️ Méthode : Le Doute Méthodique")
    st.markdown("""
### Pourquoi cet outil ?

Cet outil est conçu pour des **ateliers EMI** : il ne remplace pas votre jugement,
il l'entraîne. La séquence est volontairement construite pour que vous consultiez
les sources *avant* de voir l'analyse IA.

---

### Les 4 principes de l'atelier

**1. Formulez d'abord votre propre hypothèse**  
Avant de cliquer sur quoi que ce soit, qu'est-ce qui vous rend méfiant(e) ?

**2. Consultez les sources institutionnelles**  
Les boutons renvoient vers des médias de référence et des institutions
(INSEE, OMS, INSERM…). Ils fournissent le contexte légal et factuel du domaine.

**3. Rédigez votre bilan avant de voir l'IA**  
C'est l'étape la plus importante. L'IA structure le raisonnement, elle ne pense pas à votre place.

**4. Comparez et discutez**  
Là où votre bilan et l'analyse IA divergent : c'est exactement là que se trouve l'apprentissage.

---

### Architecture technique

| Composant | Rôle | Gratuit |
|-----------|------|---------|
| **Groq** (GPT OSS 20B) | Analyse rapide (requêtes courtes) | ✅ 1 000 req/jour |
| **Groq** (GPT OSS 120B) | Analyse complète (requêtes complexes) | ✅ 1 000 req/jour |
| **Tavily** | Recherche web temps réel | ✅ 1 000 req/mois |

Le modèle est sélectionné automatiquement selon la complexité de l'affirmation.

---

### Limites de l'IA

- Date de coupure : l'IA ne connaît pas les événements très récents sans Tavily.
- Elle peut se tromper sur des faits précis — la rigueur vient des **sources humaines**.
- Les verdicts sont des **orientations**, pas des jugements définitifs.

---

### Confidentialité

- Clic-droit → navigation privée pour vos recherches.
- DuckDuckGo, Qwant, Brave Search limitent le profilage.
- Les affirmations ne sont **pas stockées** entre les sessions.
""")

    st.markdown("---")
    st.markdown("### 🧠 Pour aller plus loin : Kit Esprit Critique")
    st.caption(
        "Cet outil se concentre sur la vérification d'une affirmation précise. "
        "Le **Kit Esprit Critique** (Les RochDur) va plus loin : 15 applications ludiques "
        "pour travailler les biais cognitifs, les sophismes, la hiérarchie des preuves et "
        "la posture face à l'information — idéal en prolongement d'atelier."
    )

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**🕵️ L'Académie des détectives**")
        st.caption("Repérer les biais cognitifs")
        st.link_button("Lancer", "https://kit-esprit-critique.vercel.app/apps/academie-detective.html")
    with c2:
        st.markdown("**⚖️ Toutes les preuves ne se valent pas**")
        st.caption("Hiérarchiser anecdote, étude, consensus…")
        st.link_button("Lancer", "https://kit-esprit-critique.vercel.app/apps/toutes-les-preuves.html")
    with c3:
        st.markdown("**🎯 Logic Quest**")
        st.caption("Débusquer les sophismes")
        st.link_button("Lancer", "https://kit-esprit-critique.vercel.app/apps/logic-quest.html")

    st.link_button(
        "🔗 Accéder au kit complet (15 applications)",
        "https://kit-esprit-critique.vercel.app",
        use_container_width=True,
    )

    st.markdown("---")
    st.markdown("### 📞 VERA — Vérification par WhatsApp ou téléphone")
    st.caption(
        "**VERA** (ONG LaRéponse.Tech) est une IA spécialisée dans la vérification d'information, "
        "qui s'appuie sur de nombreux sites de fact-checking. Elle répond en quelques secondes "
        "par WhatsApp ou téléphone — sans application à installer."
    )
    c1, c2 = st.columns(2)
    c1.link_button("💬 Contacter VERA sur WhatsApp", "https://wa.me/33974991295")
    c2.link_button("🌐 Site de VERA (askvera.org)", "https://www.askvera.org")
    st.caption("📞 Ou par téléphone : **09 74 99 12 95** (France, appel gratuit)")


# ── MODE ANIMATEUR ────────────────────────────────────────────────────────────
if mode_animateur:
    history = st.session_state.get("history", [])
    st.markdown("---")
    st.markdown("## 🎓 Vue Animateur — Toutes les analyses de la session")
    if not history:
        st.info("Aucune analyse effectuée pour l'instant.")
    else:
        for i, h in enumerate(history, 1):
            color = verdict_color(h["verdict"])
            with st.expander(
                f"#{i} · {h['ts']} · **{h['verdict'] or '?'}** — {h['query'][:60]}",
                expanded=False,
            ):
                st.markdown(
                    f"<span style='color:{color};font-size:1.1rem;font-weight:700;'>"
                    f"Verdict : {h['verdict'] or 'NON DÉTERMINÉ'}</span>",
                    unsafe_allow_html=True,
                )
                st.caption(f"Domaine : {h['cat']} · Modèle : `{h['model']}`")
                st.markdown(h["analysis"])
