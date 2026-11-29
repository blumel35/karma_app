"""
revy_detay_job.py
-----------------
Zeta Radar · FSBO / Startkey ilanlarının Revy detaylarını (fotoğraf, ilan
sahibi, telefon, açıklama, özellikler, tarihçe) okuyup zr_ilan_detay
tablosuna yazan GitHub Actions işi (29.11.2026).

Hangi ilanlar okunur? Supabase'deki zr__detay_hedefleri() karar verir:
  - danışmanların FSBO bölgelerindeki aktif mülk sahibi ilanları,
  - Startkey bölgelerindeki aktif Startkey ilanları,
  - takip / favori listelerindeki ilanlar (yayından kalkmış olsalar da),
  - hiç okunmamış olanlar önce; okunmuşlar 7 günde bir (takiptekiler 2 günde bir) tazelenir.

Revy hesabını yormamak için her istek arasında 1–1,6 sn beklenir ve bir
çalışmada en fazla MAX_ILAN ilan okunur (varsayılan 400).

Kimlik bilgileri izmir_pazar_sync ile aynı GitHub Secret'lardan gelir.
Elle test: MAX_ILAN=5 python revy_detay_job.py
"""
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
for p in (ROOT_DIR, ROOT_DIR / "core"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from revy_sync import ayarlari_oku, get_supabase  # noqa: E402
from core.revy_pazar_cek import selenium_cookie_al, session_olustur  # noqa: E402
from core.revy_detay import ilan_detay_oku, ilan_no_cikar, bekle  # noqa: E402

MAX_ILAN = int(os.environ.get("MAX_ILAN", "400"))
SURE_SINIRI_DK = int(os.environ.get("SURE_SINIRI_DK", "150"))


def giris(ayarlar):
    cookies = selenium_cookie_al(
        ayarlar.get("revy1_kullanici"), ayarlar.get("revy1_sifre"),
        ayarlar.get("revy_giris_url", "https://revy.com.tr"),
        headless=True, progress_cb=lambda m: print(m, flush=True),
    )
    return session_olustur(cookies)


def main():
    ayarlar = ayarlari_oku()
    supa = get_supabase()
    hedefler = supa.rpc("zr__detay_hedefleri", {"p_limit": MAX_ILAN}).execute().data or []
    print(f"📋 Okunacak ilan: {len(hedefler)} (en fazla {MAX_ILAN})", flush=True)
    if not hedefler:
        return

    session, headers = giris(ayarlar)
    basla = time.time()
    tamam = bulunamadi = hata = 0
    tekrar_giris = 0
    tampon = []   # başarıyla okunanlar (tüm alanlar)
    hatali = []   # okunamayanlar: yalnızca ilan_id + okunma + hata gönderilir.
                  # Ayrı paket şart: PostgREST toplu upsert'te eksik sütunları NULL yazar
                  # (fotolar NOT NULL → hata). Ayrıca yenilemede hata alan ilanın eski
                  # fotoğraf/telefon bilgisi böylece silinmez.

    def yaz():
        if tampon:
            supa.table("zr_ilan_detay").upsert(list(tampon), on_conflict="ilan_id").execute()
            tampon.clear()
        if hatali:
            supa.table("zr_ilan_detay").upsert(list(hatali), on_conflict="ilan_id").execute()
            hatali.clear()

    for n, h in enumerate(hedefler, 1):
        if (time.time() - basla) / 60 > SURE_SINIRI_DK:
            print("⏱️ Süre sınırına gelindi, kalanlar bir sonraki çalışmaya.", flush=True)
            break
        ilan_no = ilan_no_cikar(h.get("ilan_linki"))
        simdi = datetime.now(timezone.utc).isoformat()
        if not ilan_no:
            bulunamadi += 1
            hatali.append({"ilan_id": str(h["id"]), "okunma": simdi, "hata": "ilan no yok"})
            continue
        try:
            uid, d = ilan_detay_oku(session, headers, ilan_no)
        except PermissionError:
            if tekrar_giris >= 2:
                print("❌ Revy oturumu tekrar tekrar düşüyor, iş durduruldu.", flush=True)
                break
            tekrar_giris += 1
            print("🔐 Oturum düştü, yeniden giriş yapılıyor…", flush=True)
            session, headers = giris(ayarlar)
            continue
        except Exception as e:  # noqa: BLE001
            hata += 1
            hatali.append({"ilan_id": str(h["id"]), "okunma": simdi, "hata": str(e)[:300]})
            print(f"⚠️ #{ilan_no}: {e}", flush=True)
            bekle(2, 4)
            continue
        if not uid:
            bulunamadi += 1
            hatali.append({"ilan_id": str(h["id"]), "okunma": simdi, "hata": "revy'de bulunamadı"})
        else:
            tamam += 1
            tampon.append({
                "ilan_id": str(h["id"]), "revy_uuid": uid, "okunma": simdi, "hata": None,
                "fotolar": d["fotolar"], "telefonlar": d["telefonlar"], "sahip": d["sahip"], "ofis": d["ofis"],
                "aciklama": d["aciklama"], "detay": d["detay"], "gruplar": d["gruplar"],
                "ozellikler": d["ozellikler"], "tarihce": d["tarihce"], "ilan_gun": d["ilan_gun"],
                "pasif": d["pasif"], "ilan_sahipligi": d["ilan_sahipligi"],
                # Arama JSON'undan: koordinat + site adı + yayın tarihleri / fiyat değişimi
                "enlem": d["meta"].get("enlem"), "boylam": d["meta"].get("boylam"),
                "site_adi": d["meta"].get("site_adi") or (
                    None if "belirtilmem" in (d["detay"].get("Site Adı") or "belirtilmem").lower()
                    else d["detay"].get("Site Adı")),
                "revy_meta": d["meta"],
            })
        if len(tampon) + len(hatali) >= 20:
            yaz()
        if n % 25 == 0:
            print(f"… {n}/{len(hedefler)} · okunan {tamam} · bulunamayan {bulunamadi} · hata {hata}", flush=True)
        bekle()
    yaz()
    print(f"🏁 Bitti · okunan {tamam} · bulunamayan {bulunamadi} · hata {hata} · {round((time.time() - basla) / 60, 1)} dk", flush=True)


if __name__ == "__main__":
    main()
