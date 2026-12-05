from django.urls import path, re_path

from . import views

urlpatterns = [
    path("", views.home, name="site_home"),
    path("menu/", views.menu, name="site_menu"),
    path("tv/menu-board/", views.menu_board, name="site_menu_board"),
    path("tg/", views.miniapp, name="site_miniapp"),
    path("vacancies/", views.vacancies, name="site_vacancies"),
    path("vacancies/<int:vid>/", views.vacancy, name="site_vacancy"),
    path("f/<uuid:token>/", views.feedback, name="site_feedback"),
    path("manifest.webmanifest", views.manifest, name="site_manifest"),
    path("kiosk/<str:token>/", views.kiosk, name="site_kiosk"),
    path("admin-sw.js", views.admin_sw, name="admin_sw"),
    re_path(r"^admin(?:/.*)?$", views.admin_spa, name="admin_spa"),
]
