from django.urls import path
from . import views

urlpatterns = [
    path('',                          views.home,             name='home'),
    path('register/',                 views.register_view,    name='register'),
    path('login/',                    views.login_view,       name='login'),
    path('logout/',                   views.logout_view,      name='logout'),
    path('dashboard/',                views.dashboard,        name='dashboard'),
    path('data/',                     views.data_explorer,    name='data_explorer'),
    path('run/',                      views.run_algorithms,   name='run_algorithms'),
    path('results/',                  views.results,          name='results'),
    path('visualizations/',           views.visualizations,   name='visualizations'),
    path('predict/',                  views.prediction,       name='prediction'),
    path('blockchain/',               views.blockchain_view,  name='blockchain'),
    # ── Ethereum API endpoints ────────────────────────────────────────────────
    path('blockchain/eth/status/',    views.eth_status,        name='eth_status'),
    path('blockchain/eth/store/',     views.eth_store_record,  name='eth_store'),
]

