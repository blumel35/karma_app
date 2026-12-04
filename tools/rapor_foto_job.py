"""
LAB · müşteri raporu denemesi — bir ilanın emsallerinin fotoğraflarını okur.

04.12.2026 — Meltem: Zeta Radar'da kullanıcıların görmediği /lab/rapor/ sayfası
için. Hedef ilan + zr__emsal() listesindeki ilanların Revy detay sayfasından
fotoğraf linkleri okunur ve zr_rapor_foto tablosuna yazılır. Üretimdeki
zr_ilan_detay tablosuna ve günlük detay işine dokunmaz.

Ortam değişkenleri:
  ILAN_NO   rapor hazırlanacak ilanın portal numarası (ör. 1354325837)
  YENILE    1 ise daha önce okunmuş fotoğraflar da yeniden okunur
"""
import os
import sys
import time
from urllib.parse import urlparse
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
for p in (ROOT_DIR, ROOT_DIR / "core"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from revy_sync import ayarlari_oku, get_supabase  # noqa: E402
from core.revy_pazar_cek import selenium_cookie_al, session_olustur  # noqa: E402
from core.revy_detay import detay_html, detay_ayristir, ilan_detay_oku, ilan_no_cikar, bekle  # noqa: E402

ILAN_NO = (os.environ.get("ILAN_NO") or "").strip()
YENILE = os.environ.get("YENILE", "0") == "1"


def giris(ayarlar):
    cookies = selenium_cookie_al(
        ayarlar.get("revy1_kullanici"), ayarlar.get("revy1_sifre"),
        ayarlar.get("revy_giris_url", "https://revy.com.tr"),
        headless=True, progress_cb=lambda m: print(m, flush=True),
    )
    return session_olustur(cookies)


def fotolari_oku(session, headers, h):
    """Önce koordinat tablosundaki Revy kimliğiyle detay sayfasını dener; olmazsa ilan no ile arar."""
    rid = str(h.get("revy_id") or "")
    if rid and "-" in rid:   # Revy uuid biçimi
        try:
            d = detay_ayristir(detay_html(session, rid))
            if d.get("fotolar"):
                return d["fotolar"]
        except PermissionError:
            raise
        except Exception:  # noqa: BLE001
            pass
        bekle()
    no = h.get("ilan_no") or ilan_no_cikar(h.get("url"))
    if not no:
        return []
    _, d = ilan_detay_oku(session, headers, no)
    return (d or {}).get("fotolar") or []


KOVA = "rapor-foto"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def kapak_sakla(supa, h, foto):
    """Kapak fotoğrafını indirip Supabase Storage'a koyar (bazı portallar başka siteden
    gösterilen fotoğrafı engelliyor). Başarısız olursa None döner, orijinal link kalır."""
    import requests
    ilan_url = h.get("url") or ""
    kok = f"{urlparse(ilan_url).scheme}://{urlparse(ilan_url).netloc}/" if ilan_url.startswith("http") else ""
    try:
        r = requests.get(foto, headers={"User-Agent": UA, "Referer": kok or foto,
                                        "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"}, timeout=20)
        tur = (r.headers.get("content-type") or "").split(";")[0]
        if r.status_code != 200 or not tur.startswith("image/") or len(r.content) < 2000:
            print(f"   foto indirilemedi #{h.get('ilan_no')}: {r.status_code} {tur}", flush=True)
            return None
        uz = {"image/png": "png", "image/webp": "webp", "image/avif": "avif"}.get(tur, "jpg")
        yol = f"{h['revy_id']}.{uz}"
        supa.storage.from_(KOVA).upload(yol, r.content, {"content-type": tur, "upsert": "true"})
        return supa.storage.from_(KOVA).get_public_url(yol).rstrip("?")
    except Exception as e:  # noqa: BLE001
        print(f"   foto saklanamadı #{h.get('ilan_no')}: {e}", flush=True)
        return None


def main():
    if not ILAN_NO:
        print("❌ ILAN_NO verilmedi", flush=True)
        sys.exit(1)
    supa = get_supabase()
    hedefler = supa.rpc("zr__rapor_foto_hedefleri", {"p_ilan_no": ILAN_NO}).execute().data or []
    if not YENILE and hedefler:
        var = supa.table("zr_rapor_foto").select("revy_id").in_("revy_id", [h["revy_id"] for h in hedefler]).is_("hata", "null").execute().data or []
        okunmus = {v["revy_id"] for v in var}
        hedefler = [h for h in hedefler if h["revy_id"] not in okunmus]
    print(f"📋 #{ILAN_NO} · okunacak ilan: {len(hedefler)}", flush=True)
    if not hedefler:
        return

    session, headers = giris(ayarlari_oku())
    basla = time.time()
    tamam = bos = 0
    for n, h in enumerate(hedefler, 1):
        simdi = datetime.now(timezone.utc).isoformat()
        try:
            fotolar = fotolari_oku(session, headers, h)
        except PermissionError:
            print("🔐 Oturum düştü, yeniden giriş…", flush=True)
            session, headers = giris(ayarlari_oku())
            fotolar = fotolari_oku(session, headers, h)
        except Exception as e:  # noqa: BLE001
            supa.table("zr_rapor_foto").upsert({"revy_id": h["revy_id"], "ilan_no": h.get("ilan_no"), "okunma": simdi,
                                                "hata": str(e)[:300]}, on_conflict="revy_id").execute()
            print(f"⚠️ #{h.get('ilan_no')}: {e}", flush=True)
            bekle(2, 4)
            continue
        kapak = fotolar[:1]
        if kapak:
            sakli = kapak_sakla(supa, h, kapak[0])
            if sakli:
                kapak = [sakli, kapak[0]]
        supa.table("zr_rapor_foto").upsert({"revy_id": h["revy_id"], "ilan_no": h.get("ilan_no"), "fotolar": kapak,
                                            "okunma": simdi, "hata": None if fotolar else "fotoğraf yok"},
                                           on_conflict="revy_id").execute()
        tamam += bool(fotolar)
        bos += not fotolar
        if n % 10 == 0:
            print(f"… {n}/{len(hedefler)} · fotoğraflı {tamam} · fotoğrafsız {bos}", flush=True)
        bekle()
    print(f"🏁 Bitti · fotoğraflı {tamam} · fotoğrafsız {bos} · {round((time.time() - basla) / 60, 1)} dk", flush=True)


if __name__ == "__main__":
    main()
