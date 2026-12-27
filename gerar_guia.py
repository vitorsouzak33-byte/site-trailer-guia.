import urllib.request
import gzip
import xml.etree.ElementTree as ET
import json
import re
import unicodedata
from datetime import datetime, timezone, timedelta

FONTES_XMLTV = [
    "https://epgshare01.online/epgshare01/epg_ripper_BR1.xml.gz",
    "https://open-epg.com/files/brazil1.xml.gz",
    "https://open-epg.com/files/brazil2.xml.gz",
]

TZ_BR = timezone(timedelta(hours=-3))

CIDADES = {
    "SAO PAULO": "SP",
    "S O PAULO": "SP",
    "CAMPINAS": "SP",
    "RIO DE JANEIRO": "RJ",
    "BELO HORIZONTE": "MG",
    "BRASILIA": "DF",
    "CURITIBA": "PR",
    "PORTO ALEGRE": "RS",
    "SALVADOR": "BA",
    "RECIFE": "PE",
    "FORTALEZA": "CE",
    "RIO BRANCO": "AC",
    "MACEIO": "AL",
    "MACAPA": "AP",
    "MANAUS": "AM",
    "VITORIA": "ES",
    "GOIANIA": "GO",
    "SAO LUIS": "MA",
    "CUIABA": "MT",
    "CAMPO GRANDE": "MS",
    "BELEM": "PA",
    "JOAO PESSOA": "PB",
    "TERESINA": "PI",
    "NATAL": "RN",
    "PORTO VELHO": "RO",
    "BOA VISTA": "RR",
    "FLORIANOPOLIS": "SC",
    "ARACAJU": "SE",
    "PALMAS": "TO",
}

SIGLAS = (
    "AC|AL|AP|AM|BA|CE|DF|ES|GO|MA|MT|MS|MG|"
    "PA|PB|PR|PE|PI|RJ|RN|RS|RO|RR|SC|SP|SE|TO"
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


def norm_name(name):
    s = re.sub(r"\.(br|tv|hd|sd|fhd|4k)$", "", name.strip(), flags=re.I)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-zA-Z0-9\s]", " ", s)
    s = s.upper()
    s = re.sub(r"\b(FHD|UHD|4K|HD|SD|H265|HEVC|BR|PT|ALT|BACKUP)\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip()

    regiao = ""

    for cidade, estado in CIDADES.items():
        padrao = r"^" + re.escape(cidade) + r"(?:\s+" + estado + r"\b)?\s+(.+)$"
        m = re.match(padrao, s)
        if m:
            regiao = estado
            s = m.group(1).strip()
            break

    if not regiao:
        m = re.match(r"^(" + SIGLAS + r")\s+(.+)$", s)
        if m:
            regiao = m.group(1)
            s = m.group(2).strip()

    sufixo = re.search(r"\s+(?:SAO PAULO|S O PAULO|SP)$", s)
    while sufixo:
        s = s[:sufixo.start()].strip()
        if not regiao:
            regiao = "SP"
        sufixo = re.search(r"\s+(?:SAO PAULO|S O PAULO|SP)$", s)

    rede = re.match(
        r"^((?:TV\s+)?(?:GLOBO|SBT|RECORD|BAND|CULTURA)(?:\s+TV)?|REDE\s*TV)"
        r"(?:\s+(" + SIGLAS + r"))?$",
        s
    )

    if rede:
        nome_rede = rede.group(1)
        estado_rede = rede.group(2) or regiao
        if estado_rede:
            return nome_rede + " " + estado_rede
        return nome_rede

    return s


def main():
    agora = datetime.now(TZ_BR)
    limite_passado = agora - timedelta(hours=3)
    limite_futuro = agora + timedelta(hours=48)
    canais_map = {}
    grade = {}

    for url in FONTES_XMLTV:
        try:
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
                if not dt_start or not dt_stop:
                    continue

                if dt_stop < limite_passado or dt_start > limite_futuro:
                    continue

                titulo = (prog.findtext("title") or "").strip()
                desc = (prog.findtext("desc") or "").strip()
                if not titulo:
                    continue

                lista = grade.setdefault(chave, [])
                item = {
                    "t": titulo,
                    "d": desc,
                    "s": int(dt_start.timestamp()),
                    "e": int(dt_stop.timestamp())
                }

                if not any(x["s"] == item["s"] and x["t"] == item["t"] for x in lista):
                    lista.append(item)

        except Exception as e:
            print(f"Aviso ao baixar {url}: {e}")

    for k in grade:
        grade[k].sort(key=lambda x: x["s"])
        grade[k] = grade[k][:30]

    if len(grade) > 0:
        with open("guia_br.json", "w", encoding="utf-8") as f:
            json.dump(grade, f, ensure_ascii=False, separators=(",", ":"))
        print(f"guia_br.json atualizado com {len(grade)} canais em {agora.isoformat()}")
    else:
        print("Nenhum canal baixado; mantendo guia_br.json anterior.")


if __name__ == "__main__":
    main()
