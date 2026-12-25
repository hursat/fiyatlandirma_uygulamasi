from django.urls import path
from . import views

urlpatterns = [
    path('', views.anasayfa, name='anasayfa'),
    path('karsilastirma/', views.tarife_karsilastirma, name='tarife_karsilastirma'),
    path('karsilastirma/elle-duzelt/', views.tarife_elle_duzelt, name='tarife_elle_duzelt'),
    path('kategori/ekle/', views.kategori_ekle, name='kategori_ekle'),
    path('kategori/sil/', views.kategori_sil, name='kategori_sil'),
]