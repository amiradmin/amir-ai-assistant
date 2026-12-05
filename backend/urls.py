from django.urls import path
from . import views
from .brain import prediction
urlpatterns = [path("bars",views.ingest),path("market",views.market),path("health",views.health),path("prediction",prediction)]
