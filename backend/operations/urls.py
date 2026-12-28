from django.urls import path
from .views import page, private_api

urlpatterns=[
    path('',page),path('sign-in',page,{'entry':'sign-in'}),path('assets/<str:asset>',page,{'entry':'asset'}),
    path('service/login',private_api('login','POST')),path('service/otp',private_api('otp','POST')),
    path('service/logout',private_api('logout','POST')),
    path('service/settings/revoke',private_api('revoke','POST')),
    path('service/users/<uuid:entity>',private_api('user')),
    path('service/users/<uuid:entity>/recovery',private_api('open','POST')),
    path('service/cases/<uuid:entity>/issue',private_api('issue','POST')),
]
for name in ['overview','users','cases','events','settings','openapi.json']:
    urlpatterns.append(path('service/'+name,private_api(name)))
