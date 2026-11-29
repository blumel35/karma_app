"""
tools/revy_bolge_test.py
------------------------
TEST (29.11.2026): Bir mahallenin Revy ilanlarını (aktif + yayından kalkan)
koordinatlarıyla birlikte Revy'nin liste JSON'undan okur, CSV'ye yazar.
MERKEZ_ILAN verilirse o ilanın YARICAP_M çevresindeki emsalleri hesaplar ve
özetini log'a basar.

Ortam değişkenleri:
  ILCE_ID        Revy district_id (Bornova = 493)
  MAHALLE_ID     Revy neighborhood_id (Kazımdirik = 36673); virgülle birden fazla
  MAX_SAYFA      her sekme için en fazla kaç sayfa (varsayılan 60)
  MERKEZ_ILAN    portal ilan no (ör. 1346355688) — boşsa sadece CSV
  YARICAP_M      varsayılan 300
  AY             emsal penceresi, ay (varsayılan 12)

Çıktı: bolge_ilanlar.csv (ve merkez verilirse bolge_emsal.csv)
"""
import csv
import math
import os
import statistics
import sys
import time
import random
from datetime import datetime, timedelta
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
for p in (ROOT_DIR, ROOT_DIR / "core"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from revy_sync import ayarlari_oku  # noqa: E402
from core.revy_pazar_cek import selenium_cookie_al, session_olustur  # noqa: E402

REVY = "https://revy.com.tr"
ILCE_ID = os.environ.get("ILCE_ID", "493").strip()
MAHALLE_IDS = [x.strip() for x in os.environ.get("MAHALLE_ID", "36673").split(",") if x.strip()]
MAX_SAYFA = int(os.environ.get("MAX_SAYFA", "60") or 60)
MERKEZ = (os.environ.get("MERKEZ_ILAN") or "").strip()
YARICAP = float(os.environ.get("YARICAP_M", "300") or 300)
AY = int(os.environ.get("AY", "12") or 12)


def bekle():
    time.sleep(random.uniform(0.9, 1.5))


def sayi(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def tarih(s):
    for f in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(s)[:10], f)
        except (TypeError, ValueError):
            pass
    return None


def satir(o, sekme):
    ds = o.get("dwelling_specification") or {}
    pc = o.get("price_changed") or {}
    site = (o.get("site_name") or "").strip()
    if "belirtilmem" in site.lower():
        site = ""
    return {
        "revy_id": o.get("id"), "sekme": sekme,
        "islem": o.get("transaction_type"), "durum": o.get("advertisement_status_text"),
        "fiyat": sayi(o.get("price")), "m2": sayi(o.get("grossm2")),
        "oda": (ds.get("number_of_rooms") or {}).get("name"),
        "kat": (ds.get("floor") or {}).get("name"),
        "toplam_kat": (ds.get("building_total_floor") or {}).get("name"),
        "bina_yasi": (ds.get("building_age") or {}).get("name"),
        "tur": (o.get("property_subtype") or {}).get("name"),
        "site_ici": o.get("in_site_text"), "site_adi": site, "esyali": o.get("has_furniture_text"),
        "sahip_tipi": (o.get("owner_type") or {}).get("name"), "ofis": o.get("office_name"),
        "rozet": (o.get("ads_owner") or {}).get("text"),
        "kaynak": (o.get("resource") or {}).get("name"), "ilan_no": o.get("advertisement_number"),
        "baslik": o.get("advertisement_title"), "mahalle": o.get("neighborhood_name"),
        "baslangic": o.get("advertisement_start_date"), "bitis": o.get("advertisement_end_date"),
        "fiyat_eski": pc.get("old"), "fiyat_degisim_tarih": pc.get("date"),
        "enlem": sayi(o.get("latitude")), "boylam": sayi(o.get("longitude")),
        "url": o.get("url"), "revy_url": o.get("detail_url"),
    }


def oku(session, headers, mahalle_id, arsiv):
    params = {
        "export": "0", "save": "false", "city_id": "41",
        "district_id[]": ILCE_ID, "neighborhood_id[]": mahalle_id,
        "property_type_id[]": "1", "per_page": "100",
    }
    if arsiv:
        params.update({"tab": "archive", "advertisement_status": "suspended"})
    else:
        params.update({"area": "all"})
    out, sayfa, son = [], 1, None
    while sayfa <= MAX_SAYFA:
        params["page"] = str(sayfa)
        r = session.get(f"{REVY}/app/portfoy/ilanlar/ajax", params=params, headers=headers, timeout=60)
        if r.status_code in (401, 419) or "/giris" in r.url:
            raise PermissionError("Revy oturumu düştü")
        try:
            j = r.json()
        except ValueError:
            print(f"  ! sayfa {sayfa}: JSON değil ({r.status_code})", flush=True)
            break
        veri = j.get("data") or []
        meta = j.get("meta") or {}
        son = meta.get("last_page") or son
        if sayfa == 1:
            print(f"  {'arşiv' if arsiv else 'aktif'} · mahalle {mahalle_id}: toplam {meta.get('total')} · "
                  f"sayfa başı {meta.get('per_page')} · {son} sayfa", flush=True)
        out += [satir(o, "arsiv" if arsiv else "aktif") for o in veri if isinstance(o, dict)]
        if not veri or (son and sayfa >= son):
            break
        sayfa += 1
        bekle()
    return out


def mesafe(a1, b1, a2, b2):
    r = 6371000
    p1, p2 = math.radians(a1), math.radians(a2)
    dp, dl = p2 - p1, math.radians(b2 - b1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def ozet(rows):
    m = next((x for x in rows if MERKEZ and (MERKEZ in str(x["ilan_no"]) or MERKEZ in str(x["url"]))), None)
    if not m:
        print(f"\n⚠️ Merkez ilan ({MERKEZ}) bu mahallenin listesinde bulunamadı.", flush=True)
        return
    if m["enlem"] is None:
        print("\n⚠️ Merkez ilanın koordinatı yok.", flush=True)
        return
    sinir = datetime.now() - timedelta(days=30 * AY)
    print(f"\n🎯 Merkez: {m['baslik']}\n   {m['oda']} · {m['m2']} m² · yaş {m['bina_yasi']} · site: {m['site_adi'] or m['site_ici']} · "
          f"{m['fiyat']:,.0f} TL · {m['fiyat']/m['m2']:,.0f} TL/m² · ({m['enlem']}, {m['boylam']})", flush=True)

    # Koordinat kalitesi: aynı noktada kaç ilan var?
    nokta = {}
    for x in rows:
        if x["enlem"] is not None:
            k = (round(x["enlem"], 5), round(x["boylam"], 5))
            nokta[k] = nokta.get(k, 0) + 1
    ust = sorted(nokta.items(), key=lambda t: -t[1])[:5]
    print("\n📍 En kalabalık koordinatlar (aynı noktaya düşen ilan sayısı): " +
          ", ".join(f"{k}: {v}" for k, v in ust), flush=True)

    yakin = []
    for x in rows:
        if x is m or x["enlem"] is None or not x["fiyat"] or not x["m2"]:
            continue
        d = mesafe(m["enlem"], m["boylam"], x["enlem"], x["boylam"])
        if d > YARICAP:
            continue
        t = tarih(x["bitis"]) if x["sekme"] == "arsiv" else datetime.now()
        if t and t < sinir:
            continue
        x["mesafe_m"] = round(d)
        x["birim"] = x["fiyat"] / x["m2"]
        yakin.append(x)

    def grup(islem, ayni_oda):
        g = [x for x in yakin if x["islem"] == islem and (not ayni_oda or x["oda"] == m["oda"])]
        return g

    for baslik, islem in (("SATILIK", "sale"), ("KİRALIK", "rent")):
        for ayni in (True, False):
            g = grup(islem, ayni)
            if not g:
                print(f"\n{baslik} · {'aynı oda' if ayni else 'tüm odalar'}: emsal yok", flush=True)
                continue
            b = sorted(x["birim"] for x in g)
            q = statistics.quantiles(b, n=4) if len(b) >= 4 else [b[0], statistics.median(b), b[-1]]
            print(f"\n{baslik} · {'aynı oda (' + str(m['oda']) + ')' if ayni else 'tüm odalar'} · {YARICAP:.0f} m · son {AY} ay: "
                  f"{len(g)} ilan ({sum(1 for x in g if x['sekme']=='aktif')} aktif) · "
                  f"medyan {statistics.median(b):,.0f} TL/m² · çeyrekler {q[0]:,.0f} – {q[-1]:,.0f}", flush=True)
            sites = {}
            for x in g:
                sites[x["site_adi"] or "(site adı yok)"] = sites.get(x["site_adi"] or "(site adı yok)", 0) + 1
            print("   siteler: " + ", ".join(f"{k} ({v})" for k, v in sorted(sites.items(), key=lambda t: -t[1])[:8]), flush=True)

    sat = [x["birim"] for x in grup("sale", True)]
    kir = [x["birim"] for x in grup("rent", True)]
    if len(sat) >= 3:
        med = statistics.median(sat)
        print(f"\n📊 Merkez ilan, aynı odalı {len(sat)} satılık emsale göre: {100*(m['fiyat']/m['m2']/med-1):+.0f}%", flush=True)
    if len(kir) >= 3 and m["islem"] == "sale":
        kira = statistics.median(kir) * m["m2"]
        print(f"💰 Tahmini kira ≈ {kira:,.0f} TL/ay ({len(kir)} kiralık emsal) · amortisman ≈ {m['fiyat']/(kira*12):.1f} yıl", flush=True)

    with open("bolge_emsal.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(yakin[0].keys()) if yakin else ["bos"])
        w.writeheader()
        for x in sorted(yakin, key=lambda t: t["mesafe_m"]):
            w.writerow(x)


def main():
    ayarlar = ayarlari_oku()
    cookies = selenium_cookie_al(
        ayarlar.get("revy1_kullanici"), ayarlar.get("revy1_sifre"),
        ayarlar.get("revy_giris_url", REVY), headless=True, progress_cb=lambda m: print(m, flush=True),
    )
    session, headers = session_olustur(cookies)
    rows = []
    for mid in MAHALLE_IDS:
        rows += oku(session, headers, mid, arsiv=False)
        rows += oku(session, headers, mid, arsiv=True)
    tekil = {}
    for x in rows:
        tekil[x["revy_id"]] = x
    rows = list(tekil.values())
    koord = sum(1 for x in rows if x["enlem"] is not None)
    print(f"\n✅ {len(rows)} ilan okundu · koordinatlı {koord} · site adı dolu {sum(1 for x in rows if x['site_adi'])}", flush=True)
    if rows:
        with open("bolge_ilanlar.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    if MERKEZ:
        ozet(rows)


if __name__ == "__main__":
    main()
