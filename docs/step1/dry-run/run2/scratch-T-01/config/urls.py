from django.contrib.staticfiles.urls import staticfiles_urlpatterns

urlpatterns: list = []
urlpatterns += staticfiles_urlpatterns()  # 只在 DEBUG=1 时生效；生产由 Caddy 发
