from functools import wraps
from django.contrib import messages
from django.shortcuts import redirect
def admin_required(view):
    @wraps(view)
    def wrapped(request,*args,**kwargs):
        if not request.user.is_authenticated: return redirect("login")
        if request.user.is_superuser or request.user.role=="ADMIN": return view(request,*args,**kwargs)
        messages.error(request,"Administrator access is required for that action.")
        return redirect("dashboard")
    return wrapped
