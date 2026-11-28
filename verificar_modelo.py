"""Pruebas financieras independientes de las bases: python verificar_modelo.py."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from codigo.curvas import Curva, diseno
from codigo.valoracion import valor, flujos, pv01, descomponer_mes


def main():
    controles=[]
    def comprobar(condicion, nombre):
        if not condicion:
            raise AssertionError(nombre)
        controles.append({"control":nombre,"aprobado":True})
    curva=Curva(np.array([5.,0,0]),2.)
    cerrado=(1+.05/2)**(-np.arange(1,61))
    comprobar(np.allclose(curva.dgrid,cerrado,rtol=0,atol=1e-13),"Curva plana: descuento semestral cerrado")
    comprobar(np.allclose(diseno([0],2),[[1,1,0]]),"Límite de Nelson-Siegel en madurez cero")
    fila=pd.Series({"fecha_inicio_nemotecnico":pd.Timestamp("2025-01-31"),
                    "fecha_vencimiento":pd.Timestamp("2027-01-31"),
                    "tasa_fija_decimal":0.,"sentido_fija":"compra_fija","nocional_usd":1e6})
    _,alpha,tiempos,_=flujos(fila,"2025-01-31")
    fila["tasa_fija_decimal"]=(1-curva.df(tiempos[-1]))/np.dot(alpha,curva.df(tiempos))
    comprobar(abs(valor(fila,"2025-01-31",curva,None))<1e-7,"Valor cero con cupón par ACT/360")
    class CurvasPlanas:
        def mes(self,fecha,bump_pb=0):
            return Curva(np.array([5.,0,0]),2.,bump_pb)
    curvas=CurvasPlanas()
    receptor=pv01(fila,"2025-01-31",curvas)
    vendedor=fila.copy();vendedor["sentido_fija"]="venta_fija"
    comprobar(receptor>0 and abs(receptor+pv01(vendedor,"2025-01-31",curvas))<1e-10,
              "PV01 de compras positivo y signo opuesto en ventas")
    comprobar(valor(fila,"2027-01-31",curva,None)==0,"Contrato vencido vale cero")
    cambio=descomponer_mes(fila,"2025-02-28","2025-03-31",curvas)
    comprobar(abs(cambio[3])<1e-10 and abs(cambio[2]-cambio[4])<1e-10,
              "Curva constante: cambio limpio solo por envejecimiento")
    destino=Path(__file__).resolve().parent/"resultados/diagnosticos/pruebas_financieras_independientes.json"
    destino.parent.mkdir(parents=True,exist_ok=True)
    destino.write_text(json.dumps(controles,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Pruebas financieras independientes aprobadas: {len(controles)}")


if __name__=="__main__":
    main()
