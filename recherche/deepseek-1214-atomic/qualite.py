"""Check observable holdout answers and safely test the longest-common-prefix function."""
import ast
import json
import re
import subprocess
import sys
import typing
from analyse import OUT,rows


def verify_code(answer):
    match=re.search(r"```(?:python)?\s*\n(.*?)```",answer,re.S|re.I)
    code=match.group(1) if match else answer
    try:tree=ast.parse(code)
    except SyntaxError:return "code non analysable"
    funcs=[f for f in tree.body if isinstance(f,ast.FunctionDef)]
    if not funcs:return "fonction absente"
    fn=funcs[0]
    allowed=(ast.FunctionDef,ast.arguments,ast.arg,ast.Load,ast.Store,ast.Return,ast.If,ast.For,ast.While,ast.Break,
             ast.Continue,ast.Assign,ast.AugAssign,ast.Name,ast.Constant,ast.Expr,ast.Subscript,ast.Slice,ast.List,
             ast.Tuple,ast.Compare,ast.BoolOp,ast.And,ast.Or,ast.UnaryOp,ast.Not,ast.USub,ast.BinOp,ast.Add,
             ast.Sub,ast.FloorDiv,ast.Mult,ast.Lt,ast.LtE,ast.Gt,ast.GtE,ast.Eq,ast.NotEq,ast.Is,ast.IsNot,
             ast.In,ast.NotIn,ast.Call,ast.Attribute,ast.comprehension,ast.GeneratorExp,ast.ListComp,ast.IfExp,
             ast.keyword,ast.Starred,ast.Raise,ast.Assert)
    funcs_allowed={"len":len,"range":range,"enumerate":enumerate,"min":min,"max":max,"zip":zip,"all":all,"any":any,
                   "sorted":sorted,"list":list,"str":str,"set":set,"tuple":tuple,"isinstance":isinstance,"TypeError":TypeError}
    for node in ast.walk(fn):
        if not isinstance(node,allowed):return "revue manuelle"
        if isinstance(node,ast.Name) and node.id.startswith("_"):return "revue manuelle"
        if isinstance(node,ast.Attribute) and node.attr not in ("startswith","endswith","join","append","sort","copy"):return "revue manuelle"
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id not in funcs_allowed:return "revue manuelle"
    if fn.decorator_list:return "revue manuelle"
    env={"__builtins__":funcs_allowed,"List":typing.List,"Sequence":typing.Sequence}
    try:
        exec(compile(ast.Module(body=[fn],type_ignores=[]),"<fonction vérifiée>","exec"),env)
        examples=[([],""),(["a"],"a"),(["floraison","flore","flotte"],"flo"),(["x","ab"],""),
                  (["","mot"],""),(["école","écorce"],"éco"),(["ab","ab"],"ab")]
        for words,expected in examples:
            if env[fn.name](list(words))!=expected:return "échec fonctionnel"
    except (ValueError,TypeError,NameError,IndexError):return "revue manuelle"
    return "7 cas corrects"


def generate():
    data=[]
    held=[r for r in rows() if r.get("suite")=="holdout"]
    for row in held:
        label=row["test"]
        answer=row["answer"].strip()
        checked=dict(profil=row["profile"],test=label,rep=row["rep"],fin=row["finish"],caracteres=len(answer))
        if label=="code" and answer:
            try:
                result=subprocess.run([sys.executable,"-X","utf8","-B",__file__,"code"],input=answer,encoding="utf-8",stdout=subprocess.PIPE,timeout=4)
                checked["fonction"]=result.stdout.strip()
            except subprocess.TimeoutExpired:checked["fonction"]="temps dépassé"
        if label=="raisonnement":
            normalized=re.sub(r"[ :hH]+","h",answer)
            checked["heures_et_ecart"]=all(item in normalized for item in ("21h27","20h42","45"))
        if label=="chat":
            checked["condensation_evoquee"]=bool(re.search("condens|rosée",answer,re.I))
        checked["reponse_identique_sans_drafter"]=any(r["profile"]=="none" and r["test"]==label and r["answer"].strip()==answer for r in held)
        data.append(checked)
    if data:(OUT/"qualite.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    return data


if __name__=="__main__":
    if len(sys.argv)>1:print(verify_code(sys.stdin.read()))
    else:generate()
