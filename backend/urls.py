from django.urls import path
from . import views
from .brain import prediction
from .sentiment import sentiment
urlpatterns = [path("bars",views.ingest),path("market",views.market),path("health",views.health),path("prediction",prediction),path("sentiment",sentiment)]

from .telemetry import telemetry,account
urlpatterns += [path("ea/telemetry",telemetry),path("account",account)]

from .gemini_skills import skills
urlpatterns += [path("gemini/skills",skills)]
