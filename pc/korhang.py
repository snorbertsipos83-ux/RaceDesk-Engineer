"""Reusable Hungarian lap calls, composed exclusively from local clips."""
import re
from kiejtes import szam

UNITS=("perc","másodperc","másodperc és","tized.","század.","ezred.",
       "Új legjobb kör!","Azonos tizeden belül.","másodperc a hátrányod.","tized a hátrányod.","ezer")


def inventory():
    return [szam(i,True) for i in (*range(100),*range(100,1000,100))]+list(UNITS)


def compose(text,code):
    m=re.search(r"(?<![\d:])(?:(\d{1,4}):)?([0-5]?\d)\.(\d{3})(.*)",text)
    if not m or code not in ("lap","pb"):
        return []
    minute,second,ms,tail=m.groups()
    clips=[]
    def add(word,delay=15):
        clips.append((word,delay))
    def number(n):
        if n>=1000:
            k,n=divmod(n,1000)
            if k>1:
                number(k)
            add("ezer",0)
            if not n:
                return
        if n>=100:
            h,n=divmod(n,100)
            add(szam(h*100,True),0)
            if n==0:
                return
        add(szam(n,True),12)
    if int(minute or 0):
        number(int(minute))
        add("perc",65)
    number(int(second))
    value=int(ms)
    add("másodperc és" if value else "másodperc",55)
    if value:
        divisor,unit=(100,"tized.") if value%100==0 else (10,"század.") if value%10==0 else (1,"ezred.")
        number(value//divisor)
        add(unit)
    clips[-1]=(clips[-1][0],290)
    if code=="pb":
        add("Új legjobb kör!")
    else:
        delta=re.fullmatch(r"\+(\d{1,5})[,.](\d) a legjobbhoz\.?",tail.lstrip(", ").strip())
        if delta:
            s,d=map(int,delta.groups())
            if s:
                number(s)
                add("másodperc és" if d else "másodperc a hátrányod.",45)
            if d:
                number(d)
                add("tized a hátrányod.")
            if not s and not d:
                add("Azonos tizeden belül.")
    return clips


def reserve(text,code):
    """Existing clips only. Preserve the leading zeros and group the three digits."""
    m=re.search(r"(?<![\d:])(?:(\d+):)?([0-5]?\d)\.(\d{3})",text)
    if not m:
        return []
    minute,seconds,ms=m.groups()
    minute=minute or "0"
    prefix=[(szam(int(minute),True)+" perc",80)] if int(minute) else []
    tail=[(x,22) for x in ms]
    tail[-1]=(tail[-1][0],290)
    if code=="pb":
        tail.append(("Új legjobb kör!",0))
    digits=[(x,35) for x in seconds.zfill(2)]
    digits[-1]=(digits[-1][0],260)
    mins=[(x,40) for x in minute]
    mins[-1]=(mins[-1][0],230)
    return [prefix+[(szam(int(seconds))+" egész",50)]+tail,
            prefix+digits+tail,mins+digits+tail]
