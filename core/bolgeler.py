# core/bolgeler.py
# -*- coding: utf-8 -*-
"""
Talep / Portföy Panosu "Bölge Odaları" görünümünün TEK ilçe→bölge kaynağı
(05.11.2026, Meltem'in onayladığı dağılım).

Bir ilçeyi başka bölgeye taşımak için SADECE bu dosyadaki listeyi
değiştirmek yeter; ekran ve sayımlar buradan okur.

İzmir ilindeki 30 ilçenin tamamı tam olarak bir bölgededir. Listede
olmayan her şey (ilçe yazılmamış, 'Diğer Bölge', başka il adı, yazım
hatası) son bölge olan "İzmir Dışı / Diğer"e düşer — kayıt asla kaybolmaz.
"""

# (anahtar, görünen ad, renk, ilçeler) — sıra ekrandaki sırayı belirler:
# Merkez | Kuzey  /  Batı | Güney  /  Çevre | İzmir Dışı
BOLGELER = [
    ("merkez", "İzmir Merkez", "#bb5f3c",
     ["Bayraklı", "Bornova", "Buca", "Gaziemir", "Karabağlar", "Konak"]),
    ("kuzey", "İzmir Kuzey", "#2f6f9f",
     ["Aliağa", "Çiğli", "Foça", "Karşıyaka", "Menemen"]),
    ("bati", "İzmir Batı / Yarımada", "#c9822b",
     ["Balçova", "Çeşme", "Güzelbahçe", "Karaburun", "Narlıdere", "Seferihisar", "Urla"]),
    ("guney", "İzmir Güney", "#2b8a6e",
     ["Menderes", "Torbalı"]),
    ("cevre", "Çevre İlçeler", "#7b5ea7",
     ["Bayındır", "Bergama", "Beydağ", "Dikili", "Kemalpaşa", "Kınık", "Kiraz", "Ödemiş", "Selçuk", "Tire"]),
    ("disi", "İzmir Dışı / Diğer", "#6d7184", []),
]

_ILCE_BOLGE = {ilce: b[0] for b in BOLGELER for ilce in b[3]}


def bolge_anahtari(ilce_adi):
    """İlçe adı (panodaki normalize hali) -> bölge anahtarı."""
    return _ILCE_BOLGE.get((ilce_adi or "").strip(), "disi")


def tum_ilceler():
    return [i for b in BOLGELER for i in b[3]]
