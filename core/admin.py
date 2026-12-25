from django.contrib import admin
from .models import MusteriKategorisi, TarifeDosyasi, HizmetListesi, TarifeKarsilastirma

admin.site.register(MusteriKategorisi)
admin.site.register(TarifeDosyasi)
admin.site.register(HizmetListesi)
admin.site.register(TarifeKarsilastirma)