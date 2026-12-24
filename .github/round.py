import json, sys, time, urllib.request as u
B="http://127.0.0.1:3691"; H={"X-Eggy":"1","Origin":B,"Content-Type":"application/json"}
def post(w,d):
    try: return u.urlopen(u.Request(B+"/api/"+w,json.dumps(d).encode(),H),timeout=900).read().decode()
    except Exception as e: return getattr(e,"read",lambda:str(e).encode())().decode()
def show(k,s):
    for l in s.split("\n"): print("OUT",k,l,flush=True)
show("brain",u.urlopen(B+"/api/hjerne").read().decode())
def write(**d):
    t=time.time(); ls=[json.loads(x) for x in post("skriv",d).splitlines() if x]
    e=[x["error"] for x in ls if "error" in x]; txt=[x["text"] for x in ls if "text" in x]
    raw="".join(x.get("piece","") for x in ls)
    show("time",f"{time.time()-t:.0f}s, {len(ls)} pieces {e}"); return (txt or [raw])[0]
two=["Grog","Throg"]
a=write(who=two,idea="100 pizzaer er blevet leveret, og ingen har penge",lines=12,memory=True); show("A",a); show("Acheck",post("tjek",{"who":two,"text":a}))
i=json.loads(post("gem",{"who":two,"idea":"pizza","text":a})).get("id"); post("god",{"id":i,"on":True})
m=post("husk",{"who":two,"text":a}); show("mem",m)
post("minde",{"what":"Grog har bestilt 100 pizzaer, og de står stadig i studiet","who":two,"on":True})
three=["Grog","Brian","Nørden"]
b=write(who=three,idea="Der bliver spillet en plade med Pantera",lines=12,memory=True); show("B",b); show("Bcheck",post("tjek",{"who":three,"text":b}))
c=write(who=two,text=a,change="Gør Throg sur i starten, men lad dem blive gode venner igen til sidst",lines=12,memory=False); show("C",c); show("Ccheck",post("tjek",{"who":two,"text":c}))
