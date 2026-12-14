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
  MULK           "konut" (varsayılan) ya da "arsa" (tarla/arsa/zeytinlik…; 02.12.2026)
                 Arsa modunda emsal: aynı alt tür + benzer büyüklük bandı; oda/yaş/kat yok.
  MAHALLE_ID boş bırakılırsa bütün ilçe okunur (arsa için uygun; MAX_SAYFA'yı artır).

Çıktı: bolge_ilanlar.csv (ve merkez verilirse bolge_emsal.csv)
"""
import csv
import re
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
MAHALLE_IDS = [x.strip() for x in os.environ.get("MAHALLE_ID", "36673").split(",") if x.strip()] or [None]
MULK = (os.environ.get("MULK") or "konut").strip().lower()
MULK_ID = {"konut": "1", "ticari": "2", "arsa": "3"}.get(MULK, "1")
MAX_SAYFA = int(os.environ.get("MAX_SAYFA", "60") or 60)
MERKEZ = (os.environ.get("MERKEZ_ILAN") or "").strip()
# İlan yoksa: merkez koordinat (+ m², tür, fiyat) elle verilir — ör. TKGM parsel sorgudan (02.12.2026)
MERKEZ_KOORD = (os.environ.get("MERKEZ_KOORD") or "").replace(" ", "")
MERKEZ_M2 = float((os.environ.get("MERKEZ_M2") or "0").replace(".", "").replace(",", ".") or 0)
MERKEZ_TUR = (os.environ.get("MERKEZ_TUR") or "").strip()
MERKEZ_FIYAT = float((os.environ.get("MERKEZ_FIYAT") or "0").replace(".", "").replace(",", ".") or 0)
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


def imar_oku(o):
    """Arsa ilanlarında imar durumu (Revy JSON'unda alan adı kesin değil; bulunursa)."""
    for anahtar in ("land_specification", "land", "zoning", "zoning_status", "imar_durumu"):
        v = o.get(anahtar)
        if isinstance(v, dict):
            for k, x in v.items():
                if "zon" in k or "imar" in k:
                    return x.get("name") if isinstance(x, dict) else str(x)
        elif isinstance(v, str) and v:
            return v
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
        "fiyat": sayi(o.get("price")), "m2": sayi(o.get("grossm2") or o.get("netm2") or o.get("m2") or o.get("area")),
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
        "imar": imar_oku(o),
        "ekstra_anahtarlar": ",".join(sorted(k for k in o.keys() if "land" in k or "zon" in k or "imar" in k)),
    }


def oku(session, headers, mahalle_id, arsiv):
    params = {
        "export": "0", "save": "false", "city_id": "41",
        "district_id[]": ILCE_ID, "property_type_id[]": MULK_ID, "per_page": "100",
    }
    if mahalle_id:
        params["neighborhood_id[]"] = mahalle_id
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
            print(f"  {'arşiv' if arsiv else 'aktif'} · {MULK} · {('mahalle ' + mahalle_id) if mahalle_id else 'tüm ilçe ' + ILCE_ID}: toplam {meta.get('total')} · "
                  f"sayfa başı {meta.get('per_page')} · {son} sayfa", flush=True)
        out += [satir(o, "arsiv" if arsiv else "aktif") for o in veri if isinstance(o, dict)]
        if not veri or (son and sayfa >= son):
            break
        sayfa += 1
        bekle()
    return out


def merkez_ara(session, headers):
    """Merkez ilan mahalle listesinde yoksa (ör. arşivin sayfa sınırının dışında kaldıysa)
    ilan numarasıyla doğrudan ara: önce aktif, sonra arşiv. (14.12.2026)"""
    nd = re.sub(r"\D", "", MERKEZ)
    for arsiv in (False, True):
        params = {"export": "0", "save": "false", "keyword": MERKEZ}
        params.update({"tab": "archive", "advertisement_status": "suspended", "area": "all"} if arsiv else {"area": "all"})
        try:
            r = session.get(f"{REVY}/app/portfoy/ilanlar/ajax", params=params, headers=headers, timeout=60)
            veri = (r.json() or {}).get("data") or []
        except Exception as e:  # noqa: BLE001
            print(f"  ! merkez arama hatası: {e}", flush=True)
            continue
        for o in veri:
            if isinstance(o, dict) and re.sub(r"\D", "", str(o.get("advertisement_number") or "")) == nd:
                print(f"  🔎 Merkez ilan numarayla bulundu ({'arşiv' if arsiv else 'aktif'})", flush=True)
                return satir(o, "arsiv" if arsiv else "aktif")
        bekle()
    print("  ! Merkez ilan numarayla da bulunamadı", flush=True)
    return None


def mesafe(a1, b1, a2, b2):
    r = 6371000
    p1, p2 = math.radians(a1), math.radians(a2)
    dp, dl = p2 - p1, math.radians(b2 - b1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def ozet(rows):
    m = next((x for x in rows if MERKEZ and (MERKEZ in str(x["ilan_no"]) or MERKEZ in str(x["url"]))), None)
    if not m and MERKEZ_KOORD:
        la, lo = (float(v) for v in MERKEZ_KOORD.split(",")[:2])
        m = {"baslik": f"Elle verilen konum ({MERKEZ_TUR or 'tür belirtilmedi'})", "enlem": la, "boylam": lo,
             "m2": MERKEZ_M2 or None, "tur": MERKEZ_TUR or None, "fiyat": MERKEZ_FIYAT or None,
             "oda": None, "bina_yasi": None, "site_adi": "", "site_ici": None, "kat": None, "toplam_kat": None,
             "imar": None, "islem": "sale", "ilan_no": "-", "url": ""}
    if not m:
        print(f"\n⚠️ Merkez ilan ({MERKEZ}) bu mahallenin listesinde bulunamadı.", flush=True)
        return
    if m["enlem"] is None:
        print("\n⚠️ Merkez ilanın koordinatı yok.", flush=True)
        return
    sinir = datetime.now() - timedelta(days=30 * AY)
    tanim = (f"{m['tur']} · " if MULK == "arsa" else f"{m['oda']} · ") + f"{m['m2']} m² · " + \
        ("" if MULK == "arsa" else f"yaş {m['bina_yasi']} · site: {m['site_adi'] or m['site_ici']} · ")
    fiy = f"{m['fiyat']:,.0f} TL · {m['fiyat']/m['m2']:,.0f} TL/m² · " if m.get("fiyat") and m.get("m2") else "fiyat yok · "
    print(f"\n🎯 Merkez: {m['baslik']}\n   {tanim}{fiy}({m['enlem']}, {m['boylam']})", flush=True)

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

    if MULK == "arsa":
        return ozet_arsa(m, yakin)

    def yas_bant(v):
        n = [int(t) for t in re.findall(r"\d+", str(v or ""))]
        if not n:
            return "?"
        u = max(n)
        if "üst" in str(v).lower() or u > 30:
            return "30+"
        return "0-5" if u <= 5 else "6-15" if u <= 15 else "16-30"

    def kat_tip(kat, toplam):
        k = str(kat or "").lower()
        t = [int(x) for x in re.findall(r"\d+", str(toplam or ""))]
        t = max(t) if t else None
        if any(w in k for w in ("bodrum", "kot", "zemin", "bahçe", "giriş", "villa")):
            return "alt"
        if "çatı" in k or "dubleks" in k:
            return "son"
        n = re.findall(r"\d+", k)
        if n and t:
            return "son" if int(n[0]) >= t else "ara"
        return "ara" if n else "?"

    for x in yakin + [m]:
        x["yas_bant"], x["kat_tip"] = yas_bant(x["bina_yasi"]), kat_tip(x["kat"], x["toplam_kat"])
    print(f"   merkez: yaş bandı {m['yas_bant']} · kat tipi {m['kat_tip']} ({m['kat']} / {m['toplam_kat']})", flush=True)

    SEVIYE = [
        ("aynı oda" if m["oda"] else "tüm odalar (oda bilinmiyor)", ()),
        ("+ yaş bandı", ("yas_bant",)),
        ("+ kat tipi", ("yas_bant", "kat_tip")),
    ]
    # NOT: asansör Revy liste verisinde yok; kat sayısı asansörün yerine
    # KULLANILMAZ (eski 5+ katlı asansörsüz / 4 katlı asansörlü binalar var).
    # Asansör ileride daraltılmış emsallerin detay sayfalarından okunacak.

    def grup(islem, alanlar):
        return [x for x in yakin if x["islem"] == islem and (m["oda"] is None or x["oda"] == m["oda"])
                and all(m[a] == "?" or x[a] == m[a] for a in alanlar)]

    secilen = {}
    for baslik, islem, asgari in (("SATILIK", "sale", 5), ("KİRALIK", "rent", 5)):
        print(f"\n{baslik} · {YARICAP:.0f} m · son {AY} ay · oda {m['oda']}", flush=True)
        for ad, alanlar in SEVIYE:
            g = grup(islem, alanlar)
            if not g:
                print(f"   {ad:<28} emsal yok", flush=True)
                continue
            b = sorted(x["birim"] for x in g)
            q = statistics.quantiles(b, n=4) if len(b) >= 4 else [b[0], statistics.median(b), b[-1]]
            fark = f" · merkez {100*(m['fiyat']/m['m2']/statistics.median(b)-1):+.0f}%" if islem == "sale" and m.get("fiyat") and m.get("m2") else ""
            print(f"   {ad:<28} {len(g):>3} ilan · medyan {statistics.median(b):>8,.0f} · çeyrek {q[0]:,.0f}–{q[-1]:,.0f}{fark}", flush=True)
            if len(g) >= asgari:
                secilen[islem] = (ad, g)
        if islem in secilen:
            print(f"   → kullanılan seviye: {secilen[islem][0]} ({len(secilen[islem][1])} emsal)", flush=True)

    if "sale" in secilen:
        ad, g = secilen["sale"]
        b = sorted(x["birim"] for x in g)
        med = statistics.median(b)
        if m.get("fiyat") and m.get("m2"):
            sira = sum(1 for v in b if v < m["fiyat"] / m["m2"]) / len(b)
            print(f"\n📊 SONUÇ · {ad}: emsal medyanı {med:,.0f} TL/m² · merkez {100*(m['fiyat']/m['m2']/med-1):+.0f}% · "
                  f"emsallerin %{100*sira:.0f}'inden pahalı", flush=True)
        else:
            print(f"\n📊 SONUÇ · {ad}: emsal medyanı {med:,.0f} TL/m² (merkezin fiyatı/m²'si verilmedi)", flush=True)
    if "rent" in secilen and m["islem"] == "sale" and m.get("m2"):
        ad, g = secilen["rent"]
        kira = statistics.median([x["birim"] for x in g]) * m["m2"]
        print(f"💰 Tahmini kira ≈ {kira:,.0f} TL/ay ({ad}, {len(g)} emsal) · " + (f"amortisman ≈ {m['fiyat']/(kira*12):.1f} yıl" if m.get("fiyat") else ""), flush=True)

    with open("bolge_emsal.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(yakin[0].keys()) if yakin else ["bos"])
        w.writeheader()
        for x in sorted(yakin, key=lambda t: t["mesafe_m"]):
            w.writerow(x)


def buyukluk_bandi(m2):
    if not m2:
        return "?"
    return "<2 bin m²" if m2 < 2000 else "2–10 bin m²" if m2 < 10000 else "10–50 bin m²" if m2 < 50000 else "50 bin m²+"


def ozet_arsa(m, yakin):
    """Arsa/tarla emsali: aynı alt tür, sonra + benzer büyüklük bandı. Kira yok."""
    for x in yakin + [m]:
        x["bant"] = buyukluk_bandi(x["m2"])
    print(f"   merkez: tür {m['tur']} · büyüklük bandı {m['bant']} · imar {m.get('imar') or '—'}", flush=True)
    satis = [x for x in yakin if x["islem"] == "sale"]
    mb = (m["fiyat"] / m["m2"]) if m.get("fiyat") and m.get("m2") else None
    fk = lambda med: f" · merkez {100*(mb/med-1):+.0f}%" if mb else ""
    SEV = [("tüm arsa/tarla", lambda x: True),
           ("aynı tür", lambda x: x["tur"] == m["tur"]),
           ("+ büyüklük bandı", lambda x: x["tur"] == m["tur"] and x["bant"] == m["bant"])]
    print(f"\nSATILIK · {YARICAP:.0f} m · son {AY} ay", flush=True)
    secilen = None
    for ad, kosul in SEV:
        g = [x for x in satis if kosul(x)]
        if not g:
            print(f"   {ad:<22} emsal yok", flush=True)
            continue
        b = sorted(x["birim"] for x in g)
        q = statistics.quantiles(b, n=4) if len(b) >= 4 else [b[0], statistics.median(b), b[-1]]
        med = statistics.median(b)
        print(f"   {ad:<22} {len(g):>3} ilan · medyan {med:>8,.0f} TL/m² · çeyrek {q[0]:,.0f}–{q[-1]:,.0f}"
              f"{fk(med)}", flush=True)
        if len(g) >= 5:
            secilen = (ad, g, med, q)
    if secilen:
        ad, g, med, q = secilen
        print(f"   → kullanılan seviye: {ad} ({len(g)} emsal)", flush=True)
        print(f"\n📊 SONUÇ · {ad}: emsal medyanı {med:,.0f} TL/m²" + (f" · merkez {mb:,.0f} TL/m² ({100*(mb/med-1):+.0f}%)" if mb else ""), flush=True)
        if m.get("m2"):
            print(f"💰 {m['m2']:,.0f} m² için emsal değeri ≈ {med*m['m2']:,.0f} TL "
                  f"(çeyrek aralığı {q[0]*m['m2']:,.0f} – {q[-1]*m['m2']:,.0f} TL)" + (f" · istenen fiyat {m['fiyat']:,.0f} TL" if m.get("fiyat") else ""), flush=True)
    else:
        print("\n⚠️ 5'ten az emsal: yarıçapı büyüt ya da komşu mahalleleri ekle.", flush=True)
    print("\n🔎 En yakın 10 satılık emsal:", flush=True)
    for x in sorted(satis, key=lambda t: t["mesafe_m"])[:10]:
        print(f"   {x['mesafe_m']:>5} m · {x['tur'] or '?':<12} · {x['m2']:>9,.0f} m² · {x['fiyat']:>13,.0f} TL · "
              f"{x['birim']:>7,.0f} TL/m² · {x['sekme']} · {x['ilan_no']}", flush=True)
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
    if MERKEZ and not any(MERKEZ in str(x["ilan_no"]) or MERKEZ in str(x["url"]) for x in rows):
        mx = merkez_ara(session, headers)
        if mx:
            rows.append(mx)
    koord = sum(1 for x in rows if x["enlem"] is not None)
    print(f"\n✅ {len(rows)} ilan okundu · koordinatlı {koord} · site adı dolu {sum(1 for x in rows if x['site_adi'])}", flush=True)
    if rows:
        with open("bolge_ilanlar.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    if MERKEZ or MERKEZ_KOORD:
        ozet(rows)


if __name__ == "__main__":
    main()
