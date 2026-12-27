import urllib.request
import gzip
import xml.etree.ElementTree as ET
import json
import re
from datetime import datetime, timezone, timedelta

FONTES_XMLTV = [
    "https://epgshare01.online/epgshare01/epg_ripper_BR1.xml.gz",
    "https://open-epg.com/files/brazil1.xml.gz",
    "https://open-epg.com/files/brazil2.xml.gz",
]

TZ_BR = timezone(timedelta(hours=-3))

def parse_epg_time(raw):
    m = re.match(r"^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})\s*([+-]\d{4})?", raw.strip())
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
    s = re.sub(r"[^a-zA-Z0-9\s]", " ", name.strip())
    s = re.sub(r"\s+", " ", s).strip().upper()
    s = re.sub(r"^(S\s*O\s+PAULO|SAO\s+PAULO|RIO\s+DE\s+JANEIRO|BRASILIA|BELO\s+HORIZONTE|CURITIBA|PORTO\s+ALEGRE|SALVADOR|RECIFE|FORTALEZA)\s+(SP|RJ|DF|MG|PR|RS|BA|PE|CE)?\s*", "", s)
    s = re.sub(r"\b(FHD|UHD|4K|HD|SD|H265|HEVC|BR|PT|ALT|BACKUP)\b", "", s)
    return re.sub(r"\s+", " ", s).strip()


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
