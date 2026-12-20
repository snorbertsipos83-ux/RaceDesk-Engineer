import sys
sys.path.insert(0,"pc")
import lmu_ocr
p=lmu_ocr.worker("",True)
try:
 assert p.stdout.readline().strip()=="ready"
 for phrase,hit in [('TURN ON YOUR HEADLIGHTS NOW!',True),('Switch on your headlights',True),('Headlights are now required',True),('Excessive headlight flashing',False),('Turn off your headlights',False),('Car #42: Turn on your headlights',False),('PIT LANE OPEN',False)]:
  p.stdin.write(phrase+'\n');p.stdin.flush()
  out=p.stdout.readline().strip()
  print(phrase,out)
  assert out.split()[0]==('lights' if hit else 'scanning')
finally:
 p.stdin.close();p.wait(timeout=5)
