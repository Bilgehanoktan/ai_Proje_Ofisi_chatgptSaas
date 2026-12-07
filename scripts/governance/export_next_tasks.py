"""Export 12 derived views. Optional artifact_tool is authoring-only.
No network, product runtime, repo mutation or acceptance.
"""
import argparse, csv, json, pathlib, subprocess
def main():
    p=argparse.ArgumentParser()
    p.add_argument("json",type=pathlib.Path)
    p.add_argument("--engine",type=pathlib.Path,default=pathlib.Path(__file__).with_name("derive_next_tasks.cjs"))
    p.add_argument("--xlsx",type=pathlib.Path)
    p.add_argument("--csv-dir",type=pathlib.Path)
    a=p.parse_args()
    if not a.xlsx and not a.csv_dir: p.error("choose --xlsx or --csv-dir")
    out=subprocess.run(["node",str(a.engine),str(a.json),"--views"],check=True,capture_output=True,encoding="utf-8")
    views=json.loads(out.stdout)
    if len(views)!=12 or len(views["Ana Fonksiyonlar"]["rows"])!=141: raise ValueError("unexpected scope; review schema")
    if a.csv_dir:
        a.csv_dir.mkdir(parents=True,exist_ok=True)
        for i,(name,v) in enumerate(views.items(),1):
            with (a.csv_dir/f"{i:02d}_{name}.csv").open("w",encoding="utf-8-sig",newline="") as f:
                w=csv.DictWriter(f,fieldnames=v["columns"],extrasaction="ignore",quoting=csv.QUOTE_ALL)
                w.writeheader(); w.writerows(v["rows"])
    if a.xlsx:
        from artifact_tool import Workbook, SpreadsheetFile
        wb=Workbook.create()
        for i,(name,v) in enumerate(views.items(),1):
            s=wb.worksheets.add(name); cols=v["columns"]
            rows=[[r.get(k,"") for k in cols] for r in v["rows"]]
            def safe(x): return "'"+x if isinstance(x,str) and x.startswith("=") else x
            matrix=[cols]+[[safe(x) for x in row] for row in rows]
            s.get_range_by_indexes(0,0,len(matrix),len(cols)).values=matrix
            s.get_range_by_indexes(0,0,1,len(cols)).format={"fill":"#17365D","font":{"bold":True,"color":"#FFFFFF"},"row_height":32,"wrap_text":True}
            s.freeze_panes.freeze_rows(1)
            for col,k in enumerate(cols):
                width=16 if ("ID" in k or "sırası" in k or k in ("Öncelik","Durum","Yürütülebilirlik")) else 36
                s.get_range_by_indexes(0,col,len(matrix),1).format.column_width=width
            if rows:
                body=s.get_range_by_indexes(1,0,len(rows),len(cols))
                body.format.wrap_text=True; body.format.row_height=42
                s.tables.add(s.get_range_by_indexes(0,0,len(matrix),len(cols)),True,f"View{i:02d}")
        a.xlsx.parent.mkdir(parents=True,exist_ok=True)
        SpreadsheetFile.export_xlsx(wb).save(str(a.xlsx))
    print("12 derived views; 141 stable function rows; no product test or acceptance.")
if __name__=="__main__": main()
