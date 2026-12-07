import pickle,sys
OK={('shapely.io','from_wkb'),('numpy._core.multiarray','scalar'),('numpy','dtype')}
class Safe(pickle.Unpickler):
    def find_class(self,mod,name):
        if (mod,name) not in OK: raise pickle.UnpicklingError('blocked %s.%s'%(mod,name))
        return super().find_class(mod,name)
def load(p):
    with open(p,'rb') as f: return Safe(f).load()
if __name__=='__main__':
    d=load(sys.argv[1]);print(type(d),len(d))
    x=d[0]
    for k,v in (x.items() if isinstance(x,dict) else []):print(k,type(v).__name__,str(v)[:120])
