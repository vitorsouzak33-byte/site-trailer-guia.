import urllib.request
import gzip
import xml.etree.ElementTree as ET
import json
import re
import unicodedata
from datetime import datetime, timezone, timedelta

FONTES_XMLTV = [
    "https://epgshare01.online",
    "https://epgshare01.online",
    "https://epgshare01.online",
    "https://githubusercontent.com",
]

TZ_BR = timezone(timedelta(hours=-3))

LOCALIDADES = (
    "ACRE", "ALAGOAS", "AMAPA", "AMAZONAS", "BAHIA", "CEARA",
    "DISTRITO FEDERAL", "ESPIRITO SANTO", "GOIAS", "MARANHAO",
    "MATO GROSSO", "MATO GROSSO DO SUL", "MINAS GERAIS", "PARA",
    "PARAIBA", "PARANA", "PERNAMBUCO", "PIAUI", "RIO DE JANEIRO",
    "RIO GRANDE DO NORTE", "RIO GRANDE DO SUL", "RONDONIA", "RORAIMA",
    "SANTA CATARINA", "SAO PAULO", "S O PAULO", "S PAULO", "SERGIPE",
    "TOCANTINS", "CAMPINAS", "BELO HORIZONTE", "BRASILIA", "CURITIBA",
    "PORTO ALEGRE", "SALVADOR", "RECIFE", "FORTALEZA", "RIO BRANCO",
    "MACEIO", "MACAPA", "MANAUS", "VITORIA", "GOIANIA", "SAO LUIS",
    "CUIABA", "CAMPO GRANDE", "BELEM", "JOAO PESSOA", "TERESINA",
    "NATAL", "PORTO VELHO", "BOA VISTA", "FLORIANOPOLIS", "ARACAJU",
    "PALMAS",
)

SIGLAS = (
    "AC|AL|AP|AM|BA|CE|DF|ES|GO|MA|MT|MS|MG|"
    "PA|PB|PR|PE|PI|RJ|RN|RS|RO|RR|SC|SP|SE|TO"
)

LOCAIS_ORDENADOS = "|".join(
    re.escape(nome) for nome in sorted(LOCALIDADES, key=len, reverse=True)
)

PREFIXO_LOCAL = re.compile(r"^(?:" + LOCAIS_ORDENADOS + r"|" + SIGLAS + r")\s+")
SUFIXO_LOCAL = re.compile(r"\s+(?:" + LOCAIS_ORDENADOS + r"|" + SIGLAS + r")$")

CANAIS_COM_NUMERO_REAL = {
    "ESPN 2", "ESPN 3", "ESPN 4", "ESPN 5", "ESPN 6",
    "SPORTV 2", "SPORTV 3", "SPORTV 4",
    "PREMIERE 2", "PREMIERE 3", "PREMIERE 4", "PREMIERE 5", "PREMIERE 6", "PREMIERE 7", "PREMIERE 8",
    "HBO 2", "HISTORY 2", "ARTE 1", "FRANCE 24", "BANDSPORTS 2", "BANDSPORTS 3",
    "CONMEBOL TV 2", "CONMEBOL TV 3", "CONMEBOL TV 4", "PRIME VIDEO 2", "PRIME VIDEO 3",
    "PARAMOUNT 2", "PARAMOUNT 3", "MAX 2", "MAX 3"
}

ALIASES = {
    "THE HISTORY CHANNEL": "HISTORY",
    "DISCOVERY CHANNEL": "DISCOVERY",
    "SONY MOVIES BRAZIL": "SONY MOVIES",
    "SONY CHANNEL": "SONY",
    "WARNER CHANNEL": "WARNER",
    "CARTOON NETWORK": "CARTOON",
    "REDE GLOBO": "GLOBO",
    "TV GLOBO": "GLOBO",
    "RECORD TV": "RECORD",
    "REDE RECORD": "RECORD",
    "REDE BAND": "BAND",
    "BAND TV": "BAND",
    "TV CULTURA": "CULTURA",
    "REDE TV": "REDETV",
    "STAR CHANNEL": "STAR",
    "DISCOVERY HOME HEALTH": "DISCOVERY H H",
    "UNIVERSAL TV": "UNIVERSAL",
    "UNIVERSAL CHANNEL": "UNIVERSAL",
    "SABOR ARTE": "SABOR E ARTE",
}


def parse_epg_time(raw):
    m = re.match(r"^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})\s*([+-]\d{4})?", raw.strip())
    if not m:
        return None
    y, mo, d, h, mi, s, off = m.groups()
    if off:
        sign = 1 if off[0] == "+" else -1
        tz = timezone(timedelta(hours=sign * int(off[1:3]), minutes=sign * int(off[3:5])))
    else:
        tz = timezone.utc
    return datetime(int(y), int(mo), int(d), int(h), int(mi), int(s), tzinfo=tz).astimezone(TZ_BR)


def extract_episode_label(prog, titulo, desc):
    if re.search(r"\b(?:T|S)\d+\s*E\d+\b|\bTemp\.?\s*\d+", titulo, re.I):
        return ""
    for ep_el in prog.findall("episode-num"):
        sys_attr = (ep_el.get("system") or "").lower()
        val = (ep_el.text or "").strip()
        if not val:
            continue
        if sys_attr == "xmltv_ns":
            parts = val.split(".")
            s_part = parts[0].split("/")[0].strip() if len(parts) > 0 else ""
            e_part = parts[1].split("/")[0].strip() if len(parts) > 1 else ""
            if s_part.isdigit() and e_part.isdigit():
                return f"T{int(s_part) + 1} E{int(e_part) + 1}"
            if e_part.isdigit():
                return f"E{int(e_part) + 1}"
        m_on = re.search(r"(?:S|T)\s*(\d+)\s*E\s*(\d+)", val, re.I)
        if m_on:
            return f"T{int(m_on.group(1))} E{int(m_on.group(2))}"
        m_x = re.search(r"^(\d+)\s*[xX]\s*(\d+)$", val)
        if m_x:
            return f"T{int(m_x.group(1))} E{int(m_x.group(2))}"
    return ""


def norm_name(name):
    s = re.sub(r"\.(br|tv|hd|sd|fhd|4k)$", "", name.strip(), flags=re.I)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-zA-Z0-9\s]", " ", s).upper()
    s = re.sub(r"\b(FHD|UHD|4K|HD|SD|H265|HEVC|BR|PT|ALT|BACKUP|OPCAO|SINAL|ESPELHO)\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip()

    while True:
        limpo = PREFIXO_LOCAL.sub("", s, count=1).strip()
        if limpo == s:
            break
        s = limpo

    while True:
        limpo = SUFIXO_LOCAL.sub("", s, count=1).strip()
        if limpo == s or not limpo:
            break
        s = limpo

    s = re.sub(r"\s+MG$", " MINAS GERAIS", s)

    if s not in CANAIS_COM_NUMERO_REAL:
        m_num = re.match(r"^(.+?)\s+([1-9])$", s)
        if m_num and len(m_num.group(1).strip()) >= 2:
            s = m_num.group(1).strip()

    return ALIASES.get(s, s)


def main():
    agora = datetime.now(TZ_BR)
    limite_passado = agora - timedelta(hours=3)
    limite_futuro = agora + timedelta(hours=48)
    grade = {}

    for url in FONTES_XMLTV:
        try:
            canais_map = {}
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw_bytes = resp.read()
            if url.endswith(".gz") or raw_bytes[:2] == b"\x1f\x8b":
                raw_bytes = gzip.decompress(raw_bytes)
            root = ET.fromstring(raw_bytes)

            for ch in root.findall("channel"):
                cid = ch.get("id", "")
                disp = ch.findtext("display-name") or cid
                chave = norm_name(disp)
                if cid and chave:
                    canais_map[cid] = chave

            for prog in root.findall("programme"):
                cid = prog.get("channel", "")
                chave = canais_map.get(cid) or norm_name(cid)
                if not chave:
                    continue
                dt_start = parse_epg_time(prog.get("start", ""))
                dt_stop = parse_epg_time(prog.get("stop", ""))
                if not dt_start or not dt_stop or dt_stop < limite_passado or dt_start > limite_futuro:
                    continue

                titulo = (prog.findtext("title") or "").strip()
                subtitulo = (prog.findtext("sub-title") or "").strip()
                desc = (prog.findtext("desc") or "").strip()
                if not titulo:
                    continue

                ep_label = extract_episode_label(prog, titulo, desc)
                if ep_label:
                    titulo = f"{titulo} ({ep_label})"
                if subtitulo and subtitulo.lower() not in titulo.lower() and not desc.startswith(subtitulo):
                    desc = f"{subtitulo} - {desc}".strip(" -")

                lista = grade.setdefault(chave, [])
                item = {"t": titulo, "d": desc, "s": int(dt_start.timestamp()), "e": int(dt_stop.timestamp())}
                if not any(x["s"] == item["s"] and x["t"] == item["t"] for x in lista):
                    lista.append(item)
        except Exception as e:
            print(f"Aviso ao baixar {url}: {e}")

    for k in grade:
        grade[k].sort(key=lambda x: x["s"])
        grade[k] = grade[k][:150]

    if not grade:
        raise RuntimeError("Nenhum canal baixado; mantendo guia_br.json anterior.")

    with open("guia_br.json", "w", encoding="utf-8") as f:
        json.dump(grade, f, ensure_ascii=False, separators=(",", ":"))

    print(f"guia_br.json atualizado com {len(grade)} canais em {agora.isoformat()}")


if __name__ == "__main__":
    main()
