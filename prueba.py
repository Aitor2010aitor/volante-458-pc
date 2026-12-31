"""Recorre el asistente entero con el volante simulado y comprueba el resultado."""
import json,time,urllib.request as u
B="http://127.0.0.1:8459/api/"
def post(n,**k): return json.load(u.urlopen(u.Request(B+n,json.dumps(k).encode())))
def move(f,a,b,n=40):
    for i in range(n+1): post("sim",**{f:round(a+(b-a)*i/n)}); time.sleep(.004)
post("begin"); move("steer",32768,33000,5); move("steer",33000,32768,5)
def rest():
    t=time.time()
    while not post("rest")["ok"]: assert time.time()-t<3; time.sleep(.1)
def expect(name,kind="axis"):
    t=time.time()
    while True:
        r=post("check",name=name,kind=kind)
        if r["ok"]: print(name,r["found"]); return
        assert time.time()-t<3,name; time.sleep(.05)
rest()
post("step"); move("steer",32768,300); expect("left")
post("step"); assert not post("check",name="right",kind="axis")["ok"]; move("steer",300,65200); expect("right"); move("steer",65200,32768); rest()
move("brake",0,42000); time.sleep(.9); rest(); post("step"); move("brake",42000,0); time.sleep(.6)
assert not post("check",name="gas",kind="axis")["ok"],"soltar el freno no es pisar el acelerador"
post("step"); move("gas",0,65535); expect("gas"); move("gas",65535,0); rest()
post("step"); move("brake",0,65535); expect("brake"); move("brake",65535,0); rest()
for i,n in enumerate("leva_izq leva_der a b x y arriba derecha abajo izquierda".split()):
    post("step"); post("sim",buttons=1<<i); expect(n,"button"); post("sim",buttons=0)
assert post("save")["ok"]
def live(): return json.load(u.urlopen(B+"state"))["live"]
s=live(); assert abs(s["steer"])<.05 and s["gas"]==s["brake"]==0 and not s["pressed"],s
post("sim",steer=300,gas=65535,buttons=4|64|128); s=live(); print(s)
assert s["steer"]<-.97 and s["gas"]==1 and s["brake"]==0 and set(s["pressed"])=={"a","arriba","derecha"}
post("sim",steer=48984,gas=0,brake=32768,buttons=0); s=live(); print(s); assert .45<s["steer"]<.55 and .45<s["brake"]<.55
post("sim",steer=32768,brake=0)
print("TODO OK")
