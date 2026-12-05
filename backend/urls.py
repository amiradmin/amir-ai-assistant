from django.urls import path
from . import views
urlpatterns = [path("bars",views.ingest),path("market",views.market),path("health",views.health)]
