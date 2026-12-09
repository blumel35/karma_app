"""
TKGM parsel künyesi işi — satış verisindeki (tkgm_satis) parsellerin ada/parsel,
nitelik ve Bina/BB listesini (bina sayısı, bağımsız bölüm sayısı, kat mülkiyeti /
kat irtifakı) tkgm_parsel tablosuna yazar.

05.12.2026 — Meltem: site bazında satışları doğrulamak için (satış ÷ BB = devir oranı).
Batıçim'de 22 BB'ye 28 satış yazılmıştı; bu tablo bu tür hataları yakalar.

İki istek:
  1) parsel künyesi: /api/parsel/{enlem}/{boylam}/   (TKGM bu servisi günde ~250 sorguyla sınırlıyor)
  2) bina listesi:   /api/parsel/blok/{mahalleId}/{ada}/{parsel}
Günlük sınıra takılmamak için önce site ölçeğindeki parseller (yılda MIN_SATIS+ satış) çekilir,
GUNLUK_LIMIT dolunca iş durur; ertesi gün tekrar çalıştırınca kaldığı yerden devam eder.

Ortam değişkenleri:
  TKGM_ILCE_IDS  virgülle (Bornova 541)
  MIN_SATIS      bir yılda en az bu kadar satışı olan parseller (varsayılan 5)
  GUNLUK_LIMIT   bu çalıştırmada en fazla kaç parsel (varsayılan 200)
  YENILE         1 ise daha önce çekilenleri de yeniden çeker
  SITE_KONUM     1 ise satış parselleri yerine zr_site_konum tablosundaki site noktaları işlenir:
                 her nokta için TKGM'den parsel (ada/parsel, sınır çizgisi) ve bina/BB çekilir; satış
                 verisindeki (tkgm_satis) parsellerden sınırın içinde kalanlar tkgm_parsel'e yazılır,
                 ada/parsel zr_site_parsel_elle'ye siteyle birlikte eklenir (09.12.2026 — Balçova'da
                 siteler ilanlardan TKGM parseline bağlanamıyordu; Meltem site konumlarını haritadan verdi).
"""
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
for p in (ROOT_DIR, ROOT_DIR / "core"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from revy_sync import get_supabase  # noqa: E402

API = "https://cbsapi.tkgm.gov.tr/megsiswebapi.v3.1/api"
HEADERS = {
    "Origin": "https://parselsorgu.tkgm.gov.tr",
    "Referer": "https://parselsorgu.tkgm.gov.tr/",
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36",
}
ILCELER = [int(x) for x in os.environ.get("TKGM_ILCE_IDS", "541").split(",") if x.strip()]
MIN_SATIS = int(os.environ.get("MIN_SATIS", "5") or 5)
GUNLUK_LIMIT = int(os.environ.get("GUNLUK_LIMIT", "200") or 200)
YENILE = os.environ.get("YENILE", "") in ("1", "true", "evet")
SITE_KONUM = os.environ.get("SITE_KONUM", "") in ("1", "true", "evet")
BEKLE = 1.5
ORNEK_YAZ = 2   # ilk birkaç yanıtı loga yaz (alan adlarını görmek için)


class Sinir(Exception):
    pass


def getir(url):
    for deneme in range(3):
        try:
            r = requests.get(url, headers=HEADERS, timeout=60)
        except requests.exceptions.RequestException as e:   # TKGM zaman zaman bağlantı vermiyor
            if deneme == 2:
                raise RuntimeError(f"bağlantı: {str(e)[:120]}")
            time.sleep(20 * (deneme + 1))
            continue
        if r.status_code == 200:
            try:
                return r.json()
            except ValueError:
                raise RuntimeError(f"JSON değil: {r.text[:150]!r}")
        metin = r.text[:200]
        if r.status_code == 429 or "limit" in metin.lower() or "sınır" in metin.lower():
            raise Sinir(f"HTTP {r.status_code}: {metin!r}")
        if r.status_code in (400, 404):
            raise RuntimeError(f"HTTP {r.status_code}: {metin!r}")
        time.sleep(10 * (deneme + 1))
    raise RuntimeError(f"HTTP {r.status_code}: {r.text[:150]!r}")


def anahtar(d, *adaylar):
    """Büyük/küçük harf ve alt çizgi farkını yok sayarak sözlükte anahtar arar."""
    if not isinstance(d, dict):
        return None
    norm = {k.lower().replace("_", ""): v for k, v in d.items()}
    for a in adaylar:
        if a in norm and norm[a] not in (None, ""):
            return norm[a]
    return None


def ozellikler(j):
    """GeoJSON Feature / FeatureCollection / düz sözlük → properties sözlüğü."""
    if isinstance(j, list) and j:
        j = j[0]
    if isinstance(j, dict):
        if j.get("type") == "FeatureCollection" and j.get("features"):
            j = j["features"][0]
        if isinstance(j.get("properties"), dict):
            return j["properties"]
    return j if isinstance(j, dict) else {}


def binalar(j):
    """Bina/BB listesi: içinde sözlük olan ilk listeyi bulur."""
    if isinstance(j, list):
        if j and isinstance(j[0], dict):
            return j
        for x in j:
            r = binalar(x)
            if r:
                return r
    elif isinstance(j, dict):
        for v in j.values():
            r = binalar(v)
            if r:
                return r
    return []


def alan_oku(v):
    """TKGM alanı "16.613,66" ya da "18,181.15" yazabiliyor; son ayraç ondalıktır."""
    t = "".join(c for c in str(v or "") if c.isdigit() or c in ".,")
    if not t:
        return None
    i = max(t.rfind("."), t.rfind(","))
    if i >= 0 and len(t) - i - 1 <= 2:
        return float(t[:i].replace(".", "").replace(",", "") + "." + t[i + 1:])
    return float(t.replace(".", "").replace(",", ""))


def bb_ozet(liste):
    toplam = irtifak = mulkiyet = 0
    for b in liste:
        if isinstance(b.get("properties"), dict):   # GeoJSON Feature → properties
            b = b["properties"]
        adet = anahtar(b, "bagimsizbolumadet", "bagimsizbolumsayisi", "bbadet", "bbsayisi", "adet", "sayi")
        try:
            adet = int(adet or 0)
        except (TypeError, ValueError):
            adet = 0
        nit = str(anahtar(b, "zeminkmdurum", "binanitelik", "nitelik", "binanitelikad", "tip") or "").replace("İ", "i").replace("I", "ı").lower()
        toplam += adet
        if "irtifak" in nit:
            irtifak += adet
        elif "mülkiyet" in nit or "mulkiyet" in nit:
            mulkiyet += adet
    return toplam, mulkiyet, irtifak


def adaylar(supa, ilce):
    """tkgm_satis'tan parseller: yıllık en yüksek satışı MIN_SATIS ve üstü olanlar, büyükten küçüğe."""
    yillik = defaultdict(lambda: defaultdict(int))
    konum, ham = {}, {}
    bas = 0
    while True:
        r = (supa.table("tkgm_satis").select("parsel_id,yil,sayi,enlem,boylam,ham")
             .eq("ilce_tkgm", ilce).eq("analiz_tip", 4).range(bas, bas + 999).execute())
        for s in r.data:
            pid = str(s["parsel_id"])
            yillik[pid][s["yil"]] += int(s["sayi"] or 0)
            konum[pid] = (s["enlem"], s["boylam"])
            ham[pid] = s.get("ham") or {}
        if len(r.data) < 1000:
            break
        bas += 1000
    liste = [(max(v.values()), pid) for pid, v in yillik.items() if max(v.values()) >= MIN_SATIS]
    liste.sort(reverse=True)
    return [(pid, konum[pid], ham[pid]) for _, pid in liste]


def cekilmis(supa):
    if YENILE:
        return set()
    out, bas = set(), 0
    while True:
        r = supa.table("tkgm_parsel").select("parsel_id,hata").range(bas, bas + 999).execute()
        out |= {x["parsel_id"] for x in r.data if not x.get("hata")}
        if len(r.data) < 1000:
            return out
        bas += 1000


def cokgen(j):
    """Parsel yanıtındaki sınır: [(boylam, enlem), ...] halkaları (Polygon / MultiPolygon)."""
    if isinstance(j, list) and j:
        j = j[0]
    if isinstance(j, dict) and j.get("type") == "FeatureCollection" and j.get("features"):
        j = j["features"][0]
    g = j.get("geometry") if isinstance(j, dict) else None
    if not isinstance(g, dict):
        return []
    if g.get("type") == "Polygon":
        return [g["coordinates"][0]]
    if g.get("type") == "MultiPolygon":
        return [p[0] for p in g["coordinates"]]
    return []


def icinde(lo, la, halka):
    ic = False
    n = len(halka)
    for i in range(n):
        x1, y1 = halka[i][0], halka[i][1]
        x2, y2 = halka[(i + 1) % n][0], halka[(i + 1) % n][1]
        if (y1 > la) != (y2 > la) and lo < (x2 - x1) * (la - y1) / ((y2 - y1) or 1e-12) + x1:
            ic = not ic
    return ic


def satis_noktalari(supa, ilce):
    out, bas = {}, 0
    while True:
        r = (supa.table("tkgm_satis").select("parsel_id,enlem,boylam")
             .eq("ilce_tkgm", ilce).eq("analiz_tip", 4).range(bas, bas + 999).execute())
        for s in r.data:
            if s["enlem"] is not None:
                out[str(s["parsel_id"])] = (float(s["enlem"]), float(s["boylam"]))
        if len(r.data) < 1000:
            return out
        bas += 1000


def site_konum():
    supa = get_supabase()
    r = supa.table("zr_site_konum").select("*").execute()
    satirlar = [x for x in r.data if not x.get("cekildi") or x.get("hata")]   # hatalılar yeniden denenir
    print(f"site noktası: {len(satirlar)} işlenecek", flush=True)
    noktalar = {}
    for k in satirlar[:GUNLUK_LIMIT]:
        ilce = int(k["ilce_tkgm"])
        if ilce not in noktalar:
            noktalar[ilce] = satis_noktalari(supa, ilce)
        guncel = {"cekildi": datetime.now(timezone.utc).isoformat(), "hata": None}
        try:
            jp = kaydir = None
            # Haritadaki işaret çoğu zaman yola ya da parsel aralığına düşer: bulunamazsa çevresinde 15–30 m dene
            # (TKGM günlük sorgu sınırı yüzünden en fazla 9 deneme)
            for dy, dx in [(0, 0), (15, 0), (-15, 0), (0, 15), (0, -15), (30, 0), (-30, 0), (0, 30), (0, -30)]:
                la0 = float(k["enlem"]) + dy / 111000
                lo0 = float(k["boylam"]) + dx / 87240
                try:
                    jp = getir(f"{API}/parsel/{la0:.7f}/{lo0:.7f}/")
                    kaydir = (dy, dx)
                    break
                except RuntimeError as e:
                    if "404" not in str(e):
                        raise
                    time.sleep(BEKLE)
            if jp is None:
                raise RuntimeError("işaretin 30 m çevresinde parsel bulunamadı")
            pr = ozellikler(jp)
            mah = anahtar(pr, "mahalleid", "mahalleref")
            ada = anahtar(pr, "adano", "ada")
            par = anahtar(pr, "parselno", "parsel")
            if not (mah and ada and par):
                raise RuntimeError("mahalle/ada/parsel bulunamadı")
            try:
                jb = getir(f"{API}/parsel/blok/{mah}/{ada}/{par}")
            except RuntimeError as e:   # "Detay Bulunamadı": parsel var, bina listesi yok
                if "404" not in str(e):
                    raise
                jb = None
            liste = binalar(jb) if jb else []
            toplam, mulk, irt = bb_ozet(liste)
            halkalar = cokgen(jp)
            # GeoJSON [boylam, enlem]; ters gelirse çevir
            halkalar = [[(p[1], p[0]) if abs(p[0] - float(k["enlem"])) < 1 else (p[0], p[1]) for p in h] for h in halkalar]
            pidler = [pid for pid, (la, lo) in noktalar[ilce].items()
                      if any(icinde(lo, la, h) for h in halkalar)] if halkalar else []
            if not pidler:   # sınır yoksa ya da içinde satış noktası yoksa: işarete 40 m içindeki EN YAKIN tek satış parseli
                yakin = sorted((((la - float(k["enlem"])) * 111000) ** 2 + ((lo - float(k["boylam"])) * 87240) ** 2, pid)
                               for pid, (la, lo) in noktalar[ilce].items())
                pidler = [yakin[0][1]] if yakin and yakin[0][0] <= 1600 else []
            guncel.update({"ada": str(ada), "parsel": str(par), "mahalle": anahtar(pr, "mahallead", "mahalle"),
                           "bina_sayisi": len(liste), "bb_adet": toplam if jb else None, "satis_parsel": pidler})
            for pid in pidler:
                la, lo = noktalar[ilce][pid]
                supa.table("tkgm_parsel").upsert({
                    "parsel_id": pid, "ilce_tkgm": ilce, "enlem": la, "boylam": lo,
                    "cekildi": guncel["cekildi"], "hata": None, "ham_parsel": jp, "ham_blok": jb,
                    "mahalle": guncel["mahalle"], "nitelik": anahtar(pr, "nitelik", "zeminnitelik"),
                    "arsa_m2": alan_oku(anahtar(pr, "alan")), "mahalle_id": int(mah), "ada": str(ada),
                    "parsel": str(par), "bina_sayisi": len(liste), "bb_adet": toplam,
                    "kat_mulkiyet_bb": mulk, "kat_irtifak_bb": irt}).execute()
            supa.table("zr_site_parsel_elle").upsert({
                "ilce_id": k["ilce_id"], "ada_parsel": f"{ada}/{par}", "site": k["site"],
                "not_": "site konumundan (zr_site_konum)"}).execute()
            print(f"  {k['site']} · {ada}/{par}: {len(liste)} bina, {toplam if jb else '?'} BB, satış parseli {len(pidler)}"
                  f"{'' if kaydir == (0, 0) else f' (işaretten {kaydir} m kaydırarak)'}", flush=True)
        except Sinir as e:
            print(f"⏸ TKGM sınırı: {e}. Yarın tekrar çalıştır.", flush=True)
            break
        except Exception as e:  # noqa: BLE001
            guncel["hata"] = str(e)[:300]
            print(f"  ! {k['site']}: {guncel['hata']}", flush=True)
        supa.table("zr_site_konum").update(guncel).eq("id", k["id"]).execute()
        time.sleep(BEKLE)
    print("✅ Bitti", flush=True)


def main():
    supa = get_supabase()
    sayac = ornek = 0
    for ilce in ILCELER:
        hedef = adaylar(supa, ilce)
        var = cekilmis(supa)
        kalan = [h for h in hedef if h[0] not in var]
        print(f"ilçe {ilce}: {len(hedef)} parsel (yılda ≥{MIN_SATIS} satış), {len(kalan)} tanesi çekilecek", flush=True)
        if hedef and ornek == 0:
            print(f"  satış kaydındaki alanlar: {sorted((hedef[0][2] or {}).keys())}", flush=True)
        for pid, (la, lo), h in kalan:
            if sayac >= GUNLUK_LIMIT:
                print(f"⏸ Günlük sınır ({GUNLUK_LIMIT}) doldu; yarın tekrar çalıştır, kaldığı yerden devam eder.", flush=True)
                print("✅ Bitti", flush=True)
                return
            satir = {"parsel_id": pid, "ilce_tkgm": ilce, "enlem": la, "boylam": lo,
                     "cekildi": datetime.now(timezone.utc).isoformat(), "hata": None}
            try:
                mah = anahtar(h, "mahalleid")
                ada = anahtar(h, "adano", "ada")
                par = anahtar(h, "parselno", "parsel")
                if not (mah and ada and par):
                    jp = getir(f"{API}/parsel/{la}/{lo}/")
                    sayac += 1
                    pr = ozellikler(jp)
                    satir["ham_parsel"] = jp
                    if ornek < ORNEK_YAZ:
                        print(f"  örnek parsel yanıtı alanları: {sorted(pr.keys())}", flush=True)
                    mah = anahtar(pr, "mahalleid", "mahalleref")
                    ada = anahtar(pr, "adano", "ada")
                    par = anahtar(pr, "parselno", "parsel")
                    satir["mahalle"] = anahtar(pr, "mahallead", "mahalle")
                    satir["nitelik"] = anahtar(pr, "nitelik", "zeminnitelik")
                    satir["arsa_m2"] = alan_oku(anahtar(pr, "alan"))
                satir.update({"mahalle_id": int(mah) if mah else None, "ada": str(ada) if ada else None,
                              "parsel": str(par) if par else None})
                if not (mah and ada and par):
                    raise RuntimeError("mahalle/ada/parsel bulunamadı")
                jb = getir(f"{API}/parsel/blok/{mah}/{ada}/{par}")
                liste = binalar(jb)
                satir["ham_blok"] = jb
                if ornek < ORNEK_YAZ:
                    print(f"  örnek blok yanıtı: {str(jb)[:400]}", flush=True)
                    ornek += 1
                toplam, mulk, irt = bb_ozet(liste)
                satir.update({"bina_sayisi": len(liste), "bb_adet": toplam,
                              "kat_mulkiyet_bb": mulk, "kat_irtifak_bb": irt})
                print(f"  {pid} · {ada}/{par}: {len(liste)} bina, {toplam} BB", flush=True)
            except Sinir as e:
                print(f"⏸ TKGM sınırı: {e}. Yarın tekrar çalıştır.", flush=True)
                break
            except Exception as e:  # noqa: BLE001
                satir["hata"] = str(e)[:300]
                print(f"  ! {pid}: {satir['hata']}", flush=True)
            supa.table("tkgm_parsel").upsert(satir).execute()
            time.sleep(BEKLE)
    print("✅ Bitti", flush=True)


if __name__ == "__main__":
    site_konum() if SITE_KONUM else main()
