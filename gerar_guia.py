import urllib.request
import gzip
import xml.etree.ElementTree as ET
import json
import re
import unicodedata
from datetime import datetime, timezone, timedelta

# Em ordem de preferência: a primeira com a grade do canal em dia é usada.
FONTES_XMLTV = [
    "https://iptv-epg.org/files/epg-br.xml",
    "https://epgshare01.online" + "/epgshare01/epg_ripper_BR2.xml.gz",
    "https://epgshare01.online" + "/epgshare01/epg_ripper_BR1.xml.gz",
]

# Canais em que o número no fim do nome é real
CANAIS_NUMERADOS = ("ESPN", "SPORTV", "PREMIERE")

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

PREFIXO_LOCAL = re.compile(
    r"^(?:" + LOCAIS_ORDENADOS + r"|" + SIGLAS + r")\s+"
)

SUFIXO_LOCAL = re.compile(
    r"\s+(?:" + LOCAIS_ORDENADOS + r"|" + SIGLAS + r")$"
)

def parse_epg_time(raw):
    m = re.match(
        r"^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})\s*([+-]\d{4})?",
        raw.strip()
    )
    if not m:
        return None

    y, mo, d, h, mi, s, off = m.groups()

    if off:
        sign = 1 if off[0] == "+" else -1
        oh, om = int(off[1:3]), int(off[3:5])
        tz = timezone(timedelta(hours=sign * oh, minutes=sign * om))
    else:
        tz = timezone.utc

    dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s), tzinfo=tz)
    return dt.astimezone(TZ_BR)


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

    m_desc = re.search(
        r"(?:Temp(?:orada)?\.?\s*(\d+))[\s,\-–/]+(?:Ep(?:is[oó]dio)?\.?\s*(\d+))",
        desc,
        re.I
    )
    if m_desc:
        return f"T{int(m_desc.group(1))} E{int(m_desc.group(2))}"

    return ""


def norm_name(name):
    s = re.sub(r"\.(br|tv|hd|sd|fhd|4k)$", "", name.strip(), flags=re.I)
    # "HD ³" marca o sinal; sem isto o NFKD o transforma no canal "3"
    s = re.sub(r"[¹²³⁴]", " ", s)
    s = s.replace("+", " PLUS ")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-zA-Z0-9\s]", " ", s).upper()
    s = re.sub(r"\b(FHD|UHD|4K|HD|SD|H265|HEVC|BR|PT|ALT|BACKUP|OPCAO|SINAL|AND)\b", " ", s)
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

    return s


def compactar(nome):
    return nome.replace(" ", "")


def chave_titulo(titulo):
    return re.sub(r"\s*\((?:T\d+ )?E\d+\)$", "", titulo).casefold()


def main():
    agora = datetime.now(TZ_BR)
    limite_passado = agora - timedelta(hours=3)
    limite_futuro = agora + timedelta(hours=48)
    em_dia = int((agora + timedelta(hours=6)).timestamp())
    escolhidos = {}
    imagens = {}  # título -> imagem, para grades de fontes sem <icon>

    for url in FONTES_XMLTV:
        try:
            canais_map = {}
            sinais = {}
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0"}
            )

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

                if not dt_start or not dt_stop:
                    continue

                if dt_stop < limite_passado or dt_start > limite_futuro:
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

                lista = sinais.setdefault((chave, cid), [])
                item = {
                    "t": titulo,
                    "d": desc,
                    "s": int(dt_start.timestamp()),
                    "e": int(dt_stop.timestamp())
                }

                icone = prog.find("icon")
                imagem = (icone.get("src") or "").strip() if icone is not None else ""
                if imagem.startswith("http"):
                    item["i"] = imagem
                    imagens.setdefault(chave_titulo(titulo), imagem)

                if not any(
                    x["s"] == item["s"] and x["t"] == item["t"]
                    for x in lista
                ):
                    lista.append(item)

            # Um canal usa uma única grade (um sinal de uma fonte), sem misturar
            for (chave, _), lista in sinais.items():
                fim = max(x["e"] for x in lista)
                nota = (min(fim, em_dia), len(lista))
                atual = escolhidos.get(compactar(chave))
                if atual is None:
                    escolhidos[compactar(chave)] = [chave, lista, nota, url]
                    continue
                if chave.count(" ") > atual[0].count(" "):
                    atual[0] = chave
                melhor_no_mesmo = atual[3] == url and nota > atual[2]
                mais_em_dia = atual[3] != url and nota[0] > atual[2][0]
                if melhor_no_mesmo or mais_em_dia:
                    atual[1:] = [lista, nota, url]

            print(f"{url}: {len({c for c, _ in sinais})} canais")

        except (OSError, EOFError, ValueError, ET.ParseError) as e:
            print(f"Aviso ao baixar {url}: {e}")

    if not escolhidos:
        raise RuntimeError(
            "Nenhum canal baixado; mantendo guia_br.json anterior."
        )

    try:
        with open("guia_br.json", encoding="utf-8") as f:
            anterior = json.load(f)
    except (OSError, ValueError):
        anterior = {}

    # Mantém o nome já publicado, para não quebrar lembretes salvos nos apps
    for chave in anterior:
        novo = escolhidos.get(compactar(chave))
        if novo:
            novo[0] = chave

    grade = {dados[0]: dados[1] for dados in escolhidos.values()}

    # Canal que sumiu das fontes continua enquanto tiver programação válida
    for chave, lista in anterior.items():
        base = re.sub(r"\s+[2-9]$", "", chave)
        repetido = (base != chave and base not in CANAIS_NUMERADOS
                    and compactar(base) in escolhidos)
        if compactar(chave) in escolhidos or repetido:
            continue
        validos = [x for x in lista if x["e"] > agora.timestamp()]
        if validos:
            grade[chave] = validos

    for k in grade:
        grade[k].sort(key=lambda x: x["s"])
        grade[k] = grade[k][:150]
        for item in grade[k]:
            imagem = imagens.get(chave_titulo(item["t"]))
            if "i" not in item and imagem:
                item["i"] = imagem

    with open("guia_br.json", "w", encoding="utf-8") as f:
        json.dump(grade, f, ensure_ascii=False, separators=(",", ":"))

    print(
        f"guia_br.json atualizado com {len(grade)} canais "
        f"em {agora.isoformat()}"
    )


if __name__ == "__main__":
    main()
