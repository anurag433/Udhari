from rest_framework import serializers as s
from ledger.accounts import QUESTIONS
from ledger.models import User

class Strict(s.Serializer):
    def to_internal_value(self,data):
        if not isinstance(data,dict) or set(data)-set(self.fields):
            raise s.ValidationError({'non_field_errors':['Unexpected request fields.']})
        return super().to_internal_value(data)

def secret(size=512):
    return s.CharField(max_length=size,trim_whitespace=False,write_only=True)

class Empty(Strict):
    pass

class Username(Strict):
    username = s.RegexField(r'^[a-zA-Z0-9_.]{3,40}$')

class Login(Username):
    password = secret()

class OTP(Strict):
    otp = s.RegexField(r'^[0-9]{6}$',write_only=True)

class Reauth(Strict):
    password = secret()

class Challenge(Username):
    question = s.IntegerField(min_value=0,max_value=len(QUESTIONS)-1)
    answer = secret(200)
    assistance_key = secret(128)

class Reset(Username):
    code = secret(128)
    password = s.CharField(min_length=15,max_length=512,trim_whitespace=False,write_only=True)
    confirm = secret()
    def validate(self,data):
        if data['password']!=data['confirm']:
            raise s.ValidationError('Passwords must match.')
        return data

class PageQuery(Strict):
    page = s.IntegerField(min_value=1,max_value=1000000,default=1)

class UserQuery(PageQuery):
    search = s.CharField(max_length=80,required=False,allow_blank=True,default='')
    status = s.ChoiceField(choices=['all','active','inactive'],default='all')
    sort = s.ChoiceField(choices=['newest','oldest','username'],default='newest')

class Directory(s.ModelSerializer):
    recovery_configured = s.BooleanField(read_only=True)
    class Meta:
        model = User
        fields = ('id','full_name','username','date_joined','last_login','is_active','recovery_configured')
        read_only_fields = fields
