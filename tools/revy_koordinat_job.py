"""
Revy koordinat işi — İzmir konut ilanlarını koordinatlarıyla izmir_ilan_koordinat tablosuna yazar.

01.12.2026 — Meltem: emsal, muhit araması (Google Maps linki + 300/600 m) ve
"İzmir'in değerli bölgeleri" ısı haritası için. Revy Excel'inde koordinat yok;
ilan listesi JSON'u (/app/portfoy/ilanlar/ajax) sayfa sayfa (20'şer) okunur.
Revy'yi yormamak için istekler arasında 1–1,6 sn beklenir.

Ortam değişkenleri:
  ILCE_IDS    Revy district_id listesi, virgülle. Bayraklı 490, Balçova 488, Bornova 493, Buca 494, Çeşme 495,
              Çiğli 496, Dikili 497, Foça 498, Gaziemir 499, Güzelbahçe 500, Karabağlar 501, Karaburun 502,
              Karşıyaka 503, Kemalpaşa 504, Konak 507, Menderes 508, Menemen 509, Narlıdere 510,
              Seferihisar 512, Torbalı 515, Urla 516
  SEKMELER    "aktif", "arsiv" ya da "aktif,arsiv" (varsayılan: ikisi)
  ARSIV_AY    Arşivde kaç ay geriye gidilsin (varsayılan 12)
  MAX_SAYFA   Sekme başına en fazla sayfa (varsayılan 1500, güvenlik sınırı)
  ARSIV_DILIM Arşivi kaç günlük dilimlerle okusun (varsayılan 30). Revy tek sorguda
              en fazla 10.000 ilan veriyor; dilimlerle bu sınıra takılmadan
              tüm arşiv gelir. 0 = tek sorgu (eski davranış).

09.12.2026 — GUNLUK=1: günlük hafif güncelleme (ilan tarama ve yatırım tarama güncel kalsın diye).
Yalnızca aktif sekme okunur (ilçe başına ~10–15 dk); bu okumada görünmeyen eski "aktif" kayıtlar
yayından kalkmış sayılır (sekme = arsiv, bitis = bugün). Okuma yarıda kalırsa ya da Revy'nin
10.000 sınırına takılırsa işaretleme yapılmaz. Sonra yatırım tarama önbelleği yenilenir.

03.12.2026 — Bornova arşivi tek sorguda tam 10.000 satırda kesildi (yalnızca
Haziran–Kasım geldi). Arşiv artık tarih dilimleriyle okunuyor; bir dilim yine
sınıra yaklaşırsa ikiye bölünüyor.
"""
import os
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
for p in (ROOT_DIR, ROOT_DIR / "core"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from revy_sync import ayarlari_oku, get_supabase  # noqa: E402
from core.revy_pazar_cek import selenium_cookie_al, session_olustur  # noqa: E402

REVY = "https://revy.com.tr"
ILCE_IDS = [x.strip() for x in os.environ.get("ILCE_IDS", "488").split(",") if x.strip()]
SEKMELER = [x.strip() for x in os.environ.get("SEKMELER", "aktif,arsiv").split(",") if x.strip()]
ARSIV_AY = int(os.environ.get("ARSIV_AY", "12") or 12)
# 17.12.2026: arşivin en yeni N ayını atla (12 aylık okuması olan ilçeye yalnızca 13–24. ayları eklemek için ARSIV_AY=24, ARSIV_ATLA_AY=12)
ARSIV_ATLA_AY = int(os.environ.get("ARSIV_ATLA_AY", "0") or 0)
MAX_SAYFA = int(os.environ.get("MAX_SAYFA", "1500") or 1500)
ARSIV_DILIM = int(os.environ.get("ARSIV_DILIM", "30") or 0)
GUNLUK = os.environ.get("GUNLUK", "") in ("1", "true", "evet")
REVY_SINIR = 10000
SON_OKUMA = {"tamam": False, "total": None}
AKTIF_OKUMA = {"tamam": False, "sinir": False}
TABLO = "izmir_ilan_koordinat"


def bekle():
    time.sleep(random.uniform(1.0, 1.6))


def sayi(v):
    try:
        return float(str(v).replace(",", ".")) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def metin(v):
    s = (str(v).strip() if v is not None else "")
    return s or None


def kayit(o, ilce_id, sekme):
    ds = o.get("dwelling_specification") or {}
    site = (o.get("site_name") or "").strip()
    if "belirtilmem" in site.lower():
        site = ""
    pc = o.get("price_changed") or {}
    return {
        "revy_id": str(o.get("id")),
        "ilan_no": metin(o.get("advertisement_number")),
        "kaynak": metin((o.get("resource") or {}).get("name")),
        "url": metin(o.get("url")),
        "sekme": sekme,
        "islem": metin(o.get("transaction_type")),
        "tur": metin((o.get("property_subtype") or {}).get("name")),
        "oda": metin((ds.get("number_of_rooms") or {}).get("name")),
        "m2": sayi(o.get("grossm2")),
        "fiyat": sayi(o.get("price")),
        "fiyat_eski": sayi("".join(ch for ch in str(pc.get("old") or "") if ch.isdigit())),
        "kat": metin((ds.get("floor") or {}).get("name")),
        "toplam_kat": metin((ds.get("building_total_floor") or {}).get("name")),
        "bina_yasi": metin((ds.get("building_age") or {}).get("name")),
        "site_ici": metin(o.get("in_site_text")),
        "site_adi": site or None,
        "esyali": metin(o.get("has_furniture_text")),
        "sahip_tipi": metin((o.get("owner_type") or {}).get("name")),
        "ofis": metin(o.get("office_name")),
        "ilce_id": int(ilce_id),
        "mahalle": metin(o.get("neighborhood_name")),
        "enlem": sayi(o.get("latitude")),
        "boylam": sayi(o.get("longitude")),
        "baslangic": metin(o.get("advertisement_start_date")),
        "bitis": metin(o.get("advertisement_end_date")),
        "guncelleme": datetime.now(timezone.utc).isoformat(),
    }


def toplam_sor(session, headers, params):
    """Bir sorgunun toplam ilan sayısı (yalnızca 1. sayfa okunur)."""
    p = dict(params, page="1")
    for _ in range(3):
        r = session.get(f"{REVY}/app/portfoy/ilanlar/ajax", params=p, headers=headers, timeout=60)
        if r.status_code == 429:
            time.sleep(120)
            continue
        try:
            return int(((r.json() or {}).get("meta") or {}).get("total") or 0)
        except ValueError:
            return 0
    return 0


def arsiv_dilimleri(session, headers, temel, bas, son):
    """[bas, son] aralığını, her parçası Revy sınırının altında kalacak şekilde böler."""
    p = dict(temel, advertisement_first_date=bas.strftime("%Y-%m-%d"), advertisement_last_date=son.strftime("%Y-%m-%d"))
    n = toplam_sor(session, headers, p)
    bekle()
    if n >= REVY_SINIR * 0.95 and (son - bas).days > 1:
        orta = bas + (son - bas) / 2
        print(f"    dilim {bas:%d.%m.%Y}–{son:%d.%m.%Y}: {n} ilan, sınıra yakın → ikiye bölünüyor", flush=True)
        return arsiv_dilimleri(session, headers, temel, bas, orta) + arsiv_dilimleri(session, headers, temel, orta + timedelta(days=1), son)
    if n >= REVY_SINIR * 0.95:
        print(f"    ! dilim {bas:%d.%m.%Y}: tek günde {n} ilan, sınırda kalabilir", flush=True)
    return [(p, n)] if n else []


def sekme_oku(session, headers, supa, ilce_id, sekme):
    temel = {
        "export": "0", "save": "false", "city_id": "41",
        "district_id[]": ilce_id, "property_type_id[]": "1",
    }
    if sekme == "arsiv":
        bugun = datetime.now()
        temel.update({"tab": "archive", "advertisement_status": "suspended"})
        bas = bugun - timedelta(days=30 * ARSIV_AY)
        son = bugun - timedelta(days=30 * ARSIV_ATLA_AY) if ARSIV_ATLA_AY > 0 else bugun
        if ARSIV_ATLA_AY > 0:
            print(f"  ilçe {ilce_id} · arşiv yalnızca {bas:%d.%m.%Y} – {son:%d.%m.%Y} (en yeni {ARSIV_ATLA_AY} ay atlandı)", flush=True)
        if ARSIV_DILIM <= 0:
            parcalar = [(dict(temel, advertisement_first_date=bas.strftime("%Y-%m-%d"),
                              advertisement_last_date=son.strftime("%Y-%m-%d")), None)]
        else:
            parcalar, d = [], bas
            while d <= son:
                e = min(d + timedelta(days=ARSIV_DILIM - 1), son)
                parcalar += arsiv_dilimleri(session, headers, temel, d, e)
                d = e + timedelta(days=1)
            print(f"  ilçe {ilce_id} · arşiv: {len(parcalar)} dilim · toplam ~{sum(n or 0 for _, n in parcalar)} ilan", flush=True)
        t = k = 0
        for p, _ in parcalar:
            a, b = sayfa_oku(session, headers, supa, ilce_id, sekme, p)
            t, k = t + a, k + b
        return t, k
    # 09.12.2026 — aktif sekme satılık ve kiralık ayrı okunur: büyük ilçelerde (Buca) aktif ilan tek sorguda
    # Revy'nin 10.000 sınırını aşabilir. AKTIF_OKUMA iki okumanın da tam olup olmadığını tutar.
    t = k = 0
    AKTIF_OKUMA.update({"tamam": True, "sinir": False})
    for islem in ("sale", "rent"):
        a, b = sayfa_oku(session, headers, supa, ilce_id, sekme, dict(temel, area="all", transaction_type=islem))
        t, k = t + a, k + b
        if not SON_OKUMA["tamam"]:
            AKTIF_OKUMA["tamam"] = False
        if (SON_OKUMA["total"] or 0) >= REVY_SINIR:
            AKTIF_OKUMA["sinir"] = True
    return t, k


def sayfa_oku(session, headers, supa, ilce_id, sekme, params):
    params = dict(params)
    toplam, koordli, sayfa, son, tampon = 0, 0, 1, None, {}
    global SON_OKUMA
    SON_OKUMA = {"tamam": False, "total": None}
    while sayfa <= MAX_SAYFA:
        params["page"] = str(sayfa)
        try:
            r = session.get(f"{REVY}/app/portfoy/ilanlar/ajax", params=params, headers=headers, timeout=60)
        except Exception as e:  # ağ hatası: bir kez bekleyip yeniden dene
            print(f"  ! sayfa {sayfa}: {e} — 20 sn sonra yeniden", flush=True)
            time.sleep(20)
            continue
        if r.status_code in (401, 419) or "/giris" in r.url:
            raise PermissionError("Revy oturumu düştü")
        if r.status_code == 429:
            print("  ! Revy yavaşla dedi (429) — 2 dk bekleniyor", flush=True)
            time.sleep(120)
            continue
        try:
            j = r.json()
        except ValueError:
            print(f"  ! sayfa {sayfa}: JSON değil ({r.status_code}) — sekme bırakıldı", flush=True)
            break
        veri = [o for o in (j.get("data") or []) if isinstance(o, dict) and o.get("id")]
        meta = j.get("meta") or {}
        son = meta.get("last_page") or son
        if sayfa == 1:
            SON_OKUMA["total"] = meta.get("total")
            dilim = f" ({params.get('advertisement_first_date')} – {params.get('advertisement_last_date')})" if sekme == "arsiv" else ""
            print(f"  ilçe {ilce_id} · {sekme}{dilim}: toplam {meta.get('total')} ilan · {son} sayfa", flush=True)
            if (meta.get("total") or 0) >= REVY_SINIR:
                print(f"  ! {REVY_SINIR} sınırına takıldı — bu sorgunun bir kısmı gelmeyecek", flush=True)
        for o in veri:
            k = kayit(o, ilce_id, sekme)
            tampon[k["revy_id"]] = k
        if len(tampon) >= 200 or not veri or (son and sayfa >= son):
            if tampon:
                supa.table(TABLO).upsert(list(tampon.values()), on_conflict="revy_id").execute()
                toplam += len(tampon)
                koordli += sum(1 for x in tampon.values() if x["enlem"] is not None)
                tampon = {}
            if sayfa % 50 == 0 or not veri or (son and sayfa >= son):
                print(f"    … sayfa {sayfa}/{son} · yazılan {toplam} · koordinatlı {koordli}", flush=True)
        if not veri or (son and sayfa >= son):
            SON_OKUMA["tamam"] = True
            break
        sayfa += 1
        bekle()
    return toplam, koordli


SEMT_YONTEM = {}   # ilk çalışan istek biçimi hatırlanır


def semt_oku(session, headers, supa, ilce):
    """17.12.2026: Revy'nin semt → mahalle listesi (filtredeki /towns/levels). İlçe başına tek istek; zr_mahalle_semt'e yazılır."""
    ilce = int(ilce)
    url = f"{REVY}/towns/levels"
    denemeler = [
        ("get", {"district_id": ilce}), ("get", {"district_id[]": ilce}), ("get", {"districts[]": ilce}),
        ("get", {"district_ids[]": ilce}), ("post", {"district_id": [ilce]}), ("post", {"districts": [ilce]}),
        ("post", {"district_ids": [ilce]}), ("post", {"district_id": ilce}),
    ]
    if SEMT_YONTEM.get("y"):
        y = SEMT_YONTEM["y"]
        denemeler = [(y[0], {k: (ilce if not isinstance(v, list) else [ilce]) for k, v in y[1].items()})]
    veri = None
    for yontem, arg in denemeler:
        try:
            if yontem == "get":
                r = session.get(url, params=arg, headers=headers, timeout=60)
            else:
                r = session.post(url, json=arg, headers=dict(headers, **{"Content-Type": "application/json"}), timeout=60)
            j = r.json() if r.status_code == 200 else None
        except Exception:  # noqa: BLE001
            j = None
        if isinstance(j, dict):
            j = j.get("data")
        if isinstance(j, list) and j and all(str(t.get("district_id")) == str(ilce) for t in j if isinstance(t, dict)):
            veri = j
            SEMT_YONTEM["y"] = (yontem, arg)
            break
        bekle()
    if not veri:
        print(f"  ! ilçe {ilce} · semt listesi alınamadı (towns/levels biçimi tanınmadı)", flush=True)
        return 0
    satirlar = []
    for t in veri:
        for m in (t.get("neighborhoods") or []):
            satirlar.append({
                "ilce_id": ilce, "semt_id": t.get("id"), "semt": metin(t.get("name")),
                "mahalle_id": m.get("id"), "mahalle": metin(m.get("name")),
                "enlem": sayi(m.get("latitude")), "boylam": sayi(m.get("longitude")),
                "kuzey": sayi(m.get("north")), "guney": sayi(m.get("south")),
                "dogu": sayi(m.get("east")), "bati": sayi(m.get("west")),
            })
    if satirlar:
        supa.table("zr_mahalle_semt").upsert(satirlar, on_conflict="mahalle_id").execute()
    print(f"  ilçe {ilce} · semt listesi: {len(veri)} semt, {len(satirlar)} mahalle ({SEMT_YONTEM['y'][0]})", flush=True)
    return len(satirlar)


def gunluk_ilce(session, headers, supa, ilce):
    """Aktif ilanları tazeler, görünmeyenleri kalkmış sayar, yatırım önbelleğini yeniler."""
    basla = datetime.now(timezone.utc).isoformat()
    t, k = sekme_oku(session, headers, supa, ilce, "aktif")
    tamam, sinir = AKTIF_OKUMA["tamam"], AKTIF_OKUMA["sinir"]
    if tamam and not sinir and t > 0:
        r = (supa.table(TABLO).update({"sekme": "arsiv", "bitis": datetime.now().strftime("%Y-%m-%d"),
                                       "guncelleme": datetime.now(timezone.utc).isoformat()})
             .eq("ilce_id", int(ilce)).eq("sekme", "aktif").lt("guncelleme", basla).execute())
        print(f"  ilçe {ilce} · yayından kalkan: {len(r.data or [])}", flush=True)
    else:
        print(f"  ! ilçe {ilce}: okuma tam değil (tamam={tamam}, 10.000 sınırı={sinir}) — kalkan ilan işaretlenmedi", flush=True)
    try:
        semt_oku(session, headers, supa, ilce)
    except Exception as e:  # noqa: BLE001
        print(f"  ! ilçe {ilce} · semt listesi: {str(e)[:200]}", flush=True)
    for fn, args in (("zr_yatirim_doldur", {"p_ilce": int(ilce), "p_islem": "S"}),
                     ("zr_yatirim_doldur", {"p_ilce": int(ilce), "p_islem": "K"}),
                     ("zr_yatirim_aykiri", {"p_ilce": int(ilce)}),
                     ("zr_konum_ilce_doldur", {"p_ilce": int(ilce)}),   # 15.12.2026 konum endeksi: ilçe medyanı
                     ("zr_karne_doldur", {"p_ilce": int(ilce)})):        # 17.12.2026 bölge karnesi (mahalle profili + trend)
        try:
            n = supa.rpc(fn, args).execute().data
            print(f"  ilçe {ilce} · {fn}{'(' + args.get('p_islem', '') + ')' if 'p_islem' in args else ''}: {n}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"  ! ilçe {ilce} · {fn}: {str(e)[:200]}", flush=True)
    return t, k


def main():
    ayarlar = ayarlari_oku()
    supa = get_supabase()
    cookies = selenium_cookie_al(
        ayarlar.get("revy1_kullanici"), ayarlar.get("revy1_sifre"),
        ayarlar.get("revy_giris_url", REVY), headless=True, progress_cb=lambda m: print(m, flush=True),
    )
    session, headers = session_olustur(cookies)
    bas = time.time()
    genel = [0, 0]
    for ilce in ILCE_IDS:
        if GUNLUK:
            t, k = gunluk_ilce(session, headers, supa, ilce)
            genel[0] += t
            genel[1] += k
            continue
        for sekme in SEKMELER:
            t, k = sekme_oku(session, headers, supa, ilce, sekme)
            genel[0] += t
            genel[1] += k
        # 15.12.2026: tam okumadan sonra da konum endeksi ilçe medyanı (daire + villa) yenilensin (yeni ilçe ilk gün kullanılabilsin)
        # 17.12.2026: bölge karnesi de tam okumadan sonra hesaplansın (önce semt listesi)
        try:
            semt_oku(session, headers, supa, ilce)
        except Exception as e:  # noqa: BLE001
            print(f"  ! ilçe {ilce} · semt listesi: {str(e)[:200]}", flush=True)
        for fn in ("zr_konum_ilce_doldur", "zr_karne_doldur"):
            try:
                n = supa.rpc(fn, {"p_ilce": int(ilce)}).execute().data
                print(f"  ilçe {ilce} · {fn}: {n}", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"  ! ilçe {ilce} · {fn}: {str(e)[:200]}", flush=True)
    dk = (time.time() - bas) / 60
    print(f"\n✅ Bitti · {genel[0]} ilan yazıldı · koordinatlı {genel[1]} · {dk:.1f} dk", flush=True)


if __name__ == "__main__":
    main()
