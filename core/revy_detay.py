"""
core/revy_detay.py
------------------
Zeta Radar · Revy ilan detayı okuma (29.11.2026).

İlan Defteri'nin tarayıcı yer imi (bookmarklet) ile yaptığı işin sunucu
tarafı karşılığı: ilan no → Revy arama (ajax, keyword) → ilanın Revy
UUID'si → /app/portfoy/detay/<uuid> sayfası (düz HTML, Selenium gerekmez;
fotoğraf ve telefonlar sayfanın içinde geliyor — 29.11.2026'da
view-source ile doğrulandı) → fotoğraflar, ilan sahibi, telefonlar, ofis,
açıklama, İlan Detayları (Isıtma, Asansör, Otopark, Aidat…), özellik
grupları ve tarihçe.

Ayrıştırma mantığı İlan Defteri'ndeki dugme.js / index.html ile aynı
(innerText satırları üzerinden etiket → değer); burada BeautifulSoup
get_text('\\n') ile aynı satır yapısı elde ediliyor.
"""
import json
import random
import re
import time
from datetime import date

from bs4 import BeautifulSoup

REVY = "https://revy.com.tr"

GRUPLAR = ['İç Özellikler', 'Dış Özellikler', 'Cephe', 'Ulaşım', 'Muhit', 'Manzara', 'Konut Tipi',
           'Engelliye Uygun', 'Altyapı', 'Konum', 'Genel Özellikler']
REVY_ETIKET = ['Site içerisinde mi?', 'Site Adı', 'Eşyalı mı?', 'Net m2', 'Brüt m2', 'Bulunduğu Kat', 'Kat Sayısı',
               'Isıtma', 'Bina Yaşı', 'Balkon', 'Banyo Sayısı', 'Aidat', 'Kullanım Durumu', 'İmar Durumu',
               'Tapu Durumu', 'Aylık Kira Getirisi', 'Krediye Uygunluk', 'Takas', 'Depozito', 'Kimden', 'Otopark',
               'Asansör', 'Cephe Durumu', 'Yapı Durumu', 'Kaks (Emsal)', 'Gabari', 'Ada No', 'Parsel No',
               'Pafta No', 'Giriş Yüksekliği']
# Arama JSON'undan gelen ek bilgiler (koordinat, site adı, yayın tarihleri…), uuid → dict.
# Detay sayfası bunları vermiyor; arama cevabında zaten geliyor (29.11.2026).
ARAMA_META = {}


def _arama_meta(o):
    def sayi(v):
        try:
            return float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None
    site = (o.get("site_name") or "").strip()
    if not site or "belirtilmem" in site.lower():
        site = None
    return {
        "enlem": sayi(o.get("latitude")), "boylam": sayi(o.get("longitude")),
        "site_adi": site,
        "yayin_baslangic": o.get("advertisement_start_date"),
        "yayin_bitis": o.get("advertisement_end_date"),
        "fiyat_degisim": o.get("price_changed"),
        "ilan_no": o.get("advertisement_number"),
        "kaynak": (o.get("resource") or {}).get("name"),
    }


UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def bekle(alt=0.9, ust=1.6):
    time.sleep(random.uniform(alt, ust))


def ilan_no_cikar(ilan_linki):
    m = re.findall(r"(\d{6,})", str(ilan_linki or ""))
    return m[-1] if m else ""


# ── Revy istekleri ──────────────────────────────────────────────────────

def uuid_bul(session, headers, ilan_no):
    """Revy ilan aramasında ilan no ile UUID'leri bulur. Önce aktif, sonra arşiv."""
    for ek in ({"area": "all"}, {"area": "all", "tab": "archive", "advertisement_status": "suspended"}):
        params = {"export": "0", "keyword": ilan_no, "save": "false", **ek}
        r = session.get(f"{REVY}/app/portfoy/ilanlar/ajax", params=params, headers=headers, timeout=40)
        if r.status_code in (401, 419) or "/giris" in r.url or "login" in r.url:
            raise PermissionError("Revy oturumu düştü")
        ids = []
        try:
            veri = r.json()
            for o in (veri.get("data") or []):
                if isinstance(o, dict) and o.get("id"):
                    ARAMA_META[o["id"]] = _arama_meta(o)
                for x in UUID_RE.findall(json.dumps(o)):
                    if x not in ids:
                        ids.append(x)
        except ValueError:
            pass
        for x in re.findall(r"portfoy\\?/detay\\?/([A-Za-z0-9_-]{20,})", r.text):
            if x not in ids:
                ids.append(x)
        if ids:
            return ids[:5]
        bekle(0.4, 0.8)
    return []


def detay_html(session, uuid):
    r = session.get(f"{REVY}/app/portfoy/detay/{uuid}",
                    headers={"Accept": "text/html,application/xhtml+xml"}, timeout=40)
    if r.status_code in (401, 419) or "/giris" in r.url:
        raise PermissionError("Revy oturumu düştü")
    r.raise_for_status()
    return r.text


# ── Ayrıştırma ──────────────────────────────────────────────────────────

def _foto_anahtar(u):
    f = str(u).split("?")[0].split("#")[0].split("/")[-1].lower()
    f = re.sub(r"^(?:l?thmb|thumb|x\d+|big|small|medium|large|mini)_", "", f)
    return re.sub(r"[-_](?:thumb|thmb|small|medium|large|\d+x\d+)(?=\.)", "", f)


def _foto_tekil(liste):
    gor, cikti = {}, []
    for u in liste:
        if not u:
            continue
        k = _foto_anahtar(u)
        if k not in gor:
            gor[k] = len(cikti)
            cikti.append(u)
    return cikti


REVY_SABIT_TEL = {"02128242020"}


def _tarihce(B):
    t = {"durum": [], "fiyat": [], "sahip": ""}

    def bolum(a, b):
        i = B.find(a)
        if i < 0:
            return ""
        j = B.find(b, i + len(a)) if b else -1
        return B[i + len(a): (j if j >= 0 else i + 3000)]

    for m in re.finditer(r"Durum:\s*(Aktif|Pasif)[\s\S]*?(\d{2}\.\d{2}\.\d{4})", bolum("Durum Değişimi", "Fiyat Değişimi")):
        t["durum"].append({"durum": m.group(1), "tarih": m.group(2)})
    for m in re.finditer(r"Yeni Fiyat:\s*([\d.]+)[\s\S]*?Eski Fiyat:\s*([\d.]+)[\s\S]*?(\d{2}\.\d{2}\.\d{4})",
                         bolum("Fiyat Değişimi", "İlan Sahibi Değişimi")):
        t["fiyat"].append({"yeni": m.group(1), "eski": m.group(2), "tarih": m.group(3)})
    s = bolum("İlan Sahibi Değişimi", "İlişkilendirilmiş").strip()
    if s and not re.search(r"bulunmamaktad", s, re.I):
        t["sahip"] = s[:600]
    return t


def _etiket_deger(L, et):
    out = []
    for i, s in enumerate(L):
        if s == et and i + 1 < len(L):
            out.append(L[i + 1])
        elif s.startswith(et + "\t"):
            out.append(s[len(et):].strip())
    return out


def _aciklama_ayristir(acik):
    r = {"metin": acik, "detay": {}, "gruplar": {}}
    k = acik.find("İlan Detayları")
    if k < 0:
        r["metin"] = acik.strip()
        return r
    r["metin"] = acik[:k].strip()
    L = [x.strip() for x in acik[k + 14:].split("\n") if x.strip()]
    j = 0
    while j < len(L) and L[j] in ("Konum", "Tarihçe", "Diğer"):
        j += 1
    while j < len(L):
        s = L[j]
        sonraki = L[j + 1] if j + 1 < len(L) else ""
        if s in GRUPLAR:
            if sonraki and sonraki not in GRUPLAR and sonraki not in REVY_ETIKET:
                r["gruplar"][s] = [x.strip() for x in sonraki.split(",") if x.strip()]
                j += 1
        elif s in REVY_ETIKET:
            if sonraki and sonraki not in REVY_ETIKET and sonraki not in GRUPLAR:
                if sonraki not in ("-", "Belirtilmemiş"):
                    ad = re.sub(r" m[iı]\?$", "", s).rstrip("?")
                    r["detay"][ad] = sonraki
                j += 1
        j += 1
    return r


def _tl(s):
    return s.lower().replace("ı", "i").replace("İ", "i").replace("ş", "s").replace("ç", "c").replace("ğ", "g").replace("ü", "u").replace("ö", "o")


def ozellik_etiketleri(detay, gruplar, metin):
    """Filtrelenebilir özellik etiketleri. Önce yapılandırılmış alanlar (Revy İlan Detayları),
    yoksa seçili özellik grupları; serbest açıklama metni yalnızca 'asansörlü/otoparklı' gibi
    açık ifadeler için kullanılır."""
    hepsi = " | ".join(x for g in gruplar.values() for x in g)
    H, M = _tl(hepsi), _tl(metin or "")
    d = {k: _tl(v) for k, v in detay.items()}
    et = []

    def var_mi(alan):
        v = d.get(alan, "")
        return bool(v) and not v.startswith("yok") and v not in ("hayir", "-")

    if var_mi("Asansör") or "asansor" in H or re.search(r"asansorl[uü]", M):
        et.append("Asansör")
    if var_mi("Otopark") or "otopark" in H or "garaj" in H or re.search(r"otoparkl[iı]|kapali otopark", M):
        et.append("Otopark")
    if "dogalgaz" in d.get("Isıtma", "") or "kombi" in d.get("Isıtma", "") or "dogalgaz" in H:
        et.append("Doğalgaz")
    if var_mi("Balkon") or "balkon" in H:
        et.append("Balkon")
    if "havuz" in H or re.search(r"havuzlu", M):
        et.append("Havuz")
    if "guvenlik" in H:
        et.append("Güvenlik")
    if "ebeveyn" in H or "ebeveyn banyo" in M:
        et.append("Ebeveyn banyosu")
    if "deniz" in _tl(" ".join(gruplar.get("Manzara", []))) or "deniz manzara" in M:
        et.append("Deniz manzarası")
    if "metro" in _tl(" ".join(gruplar.get("Ulaşım", []))) or "metroya yakin" in M:
        et.append("Metroya yakın")
    kr = d.get("Krediye Uygunluk", "")
    if kr.startswith("uygun") or kr.startswith("evet"):
        et.append("Krediye uygun")
    if d.get("Takas", "").startswith(("var", "evet")):
        et.append("Takas")
    if "teras" in H:
        et.append("Teras")
    if "bahce" in H or "bahceli" in M:
        et.append("Bahçe")
    return et


def detay_ayristir(html):
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    B = soup.get_text("\n")
    L = [s.strip() for s in B.split("\n") if s.strip()]
    B = "\n".join(L)

    def dg(et):
        a = _etiket_deger(L, et)
        return a[0] if a else ""

    # Fotoğraflar: önce galeri, yoksa sayfadaki portal görselleri
    fotolar = [im.get("src") for im in soup.select("#portfolioImageSlider img") if im.get("src")]
    if not fotolar:
        fotolar = [im.get("src") for im in soup.find_all("img")
                   if (im.get("src") or "").startswith("http") and not re.search(r"logo|icon|avatar|\.svg|revy\.com\.tr/images", im.get("src"), re.I)]
    fotolar = _foto_tekil(fotolar)[:40]

    # Telefonlar: ilan detay bloklarındaki tel: linkleri (kullanıcı menülerindeki kopyalar elenir)
    tel = []
    for a in soup.select('a[href^="tel:"]'):
        n = re.sub(r"\D", "", a.get("href", ""))
        if len(n) >= 10:
            n = "0" + n[-10:]
            # 0212 824 20 20 = Revy'nin kendi destek hattı (her sayfada var) → ilan telefonu değil
            if n in REVY_SABIT_TEL:
                continue
            if n not in tel:
                tel.append(n)

    sahip_el = soup.select_one(".ad-owner a") or soup.select_one(".ad-owner")
    sahip = sahip_el.get_text(" ", strip=True) if sahip_el else dg("İlan Sahibi")
    ofis_el = soup.select_one(".office-name")
    ofis = re.sub(r"\s+", " ", ofis_el.get_text(" ", strip=True)).strip(" -") if ofis_el else dg("Ofis")

    acik = ""
    ai = B.find("İlan Açıklaması")
    if ai >= 0:
        acik = B[ai + 15:]
        kes = [x for x in (acik.find("Emlak Portalları"), acik.find("Revy Bilgi Hattı"), acik.find("Durum Değişimi")) if x > 0]
        if kes:
            acik = acik[:min(kes)]
        acik = acik[:8000].strip()
    ayr = _aciklama_ayristir(acik)
    if not ayr["metin"]:
        p = soup.select_one("p.description")
        if p:
            ayr["metin"] = p.get_text(" ", strip=True)

    g = re.search(r"İlan Tarihi\s*(\d+)\s*Gün", B)
    return {
        "fotolar": fotolar,
        "telefonlar": tel,
        "sahip": sahip[:200],
        "ofis": ofis[:200],
        "aciklama": ayr["metin"][:4000],
        "detay": ayr["detay"],
        "gruplar": ayr["gruplar"],
        "ozellikler": ozellik_etiketleri(ayr["detay"], ayr["gruplar"], ayr["metin"]),
        "tarihce": _tarihce(B),
        "ilan_gun": int(g.group(1)) if g else None,
        "pasif": bool(re.search(r"Pasif İlan", B)),
        "portal_no": re.sub(r"\D", "", dg("Portal İlan No")),
        "ilan_sahipligi": dg("İlan Sahipliği")[:100],
        "okunma_gunu": date.today().isoformat(),
    }


def ilan_detay_oku(session, headers, ilan_no):
    """İlan no → (uuid, ayrıştırılmış detay) ya da (None, None)."""
    ids = uuid_bul(session, headers, ilan_no)
    for uid in ids:
        bekle()
        html = detay_html(session, uid)
        d = detay_ayristir(html)
        pn = d.get("portal_no") or ""
        if not pn or ilan_no in pn or pn in ilan_no:
            d["meta"] = ARAMA_META.pop(uid, {}) or {}
            return uid, d
    return None, None
