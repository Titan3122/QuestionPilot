import html, sys
W,H=900,560
def e(s): return html.escape(str(s))
class S:
    def __init__(s): s.o=[]
    def add(s,x): s.o.append(x)
    def rect(s,x,y,w,h,fill='#fff',stroke='#C5CCD3',r=4,sw=1,dash=None):
        s.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"'+(f' stroke-dasharray="{dash}"' if dash else '')+'/>')
    def t(s,x,y,txt,size=12,bold=False,fill='#24292F',anchor='start'):
        s.add(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{700 if bold else 400}" fill="{fill}" text-anchor="{anchor}">{e(txt)}</text>')
    def btn(s,x,y,w,label,primary=True,h=28):
        s.rect(x,y,w,h,'#1F6FEB' if primary else '#fff','#1F6FEB' if primary else '#8C959F',5)
        s.t(x+w/2,y+h/2+4,label,12,True,'#fff' if primary else '#24292F','middle')
    def inp(s,x,y,w,label,val='',h=30):
        s.t(x,y-5,label,11,False,'#57606A'); s.rect(x,y,w,h,'#fff','#8C959F',4); s.t(x+8,y+h/2+4,val,12,False,'#6E7781')
    def badge(s,x,y,label,col):
        w=len(label)*6.6+14; s.rect(x,y,w,18,col,col,9); s.t(x+w/2,y+13,label,10,True,'#fff','middle'); return w
    def table(s,cols,rows,rh=30,hh=28,x=210,y=140):
        tw=sum(c[1] for c in cols); s.rect(x,y,tw,hh,'#EEF1F4','#C5CCD3',0)
        cx=x
        for n,w in cols: s.t(cx+8,y+18,n,11,True); cx+=w
        for i,r in enumerate(rows):
            yy=y+hh+i*rh; s.rect(x,yy,tw,rh,'#fff','#E1E4E8',0); cx=x
            for (n,w),v in zip(cols,r):
                if isinstance(v,tuple): s.badge(cx+8,yy+rh/2-9,v[0],v[1])
                else: s.t(cx+8,yy+rh/2+4,v,11)
                cx+=w
    def num(s,x,y,n):
        s.add(f'<circle cx="{x}" cy="{y}" r="10" fill="#D9730D"/><text x="{x}" y="{y+4}" font-size="11" font-weight="700" fill="#fff" text-anchor="middle">{n}</text>')
    def svg(s): return f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Arial, Helvetica, sans-serif"><rect width="{W}" height="{H}" fill="#F6F8FA"/>'+''.join(s.o)+'</svg>'
GREEN,RED,ORANGE,GREY,BLUE,PURPLE='#2DA44E','#CF222E','#D9730D','#6E7781','#1F6FEB','#8250DF'
NAV=[('Dashboard',0),('Questionnaires',0),('My tasks',0),('Answer library',0),('Documents',1),('Users',1),('Settings',1)]
def shell(title,active,admin=True,user='Dana Levi (admin)'):
    s=S(); s.rect(0,0,W,48,'#232F3E','#232F3E',0); s.t(18,30,'QuestionPilot',16,True,'#fff'); s.t(W-16,30,user+'   |   Sign out',11,False,'#C5CCD3','end'.replace('end','end'))
    s.rect(0,48,190,H-48,'#fff','#E1E4E8',0)
    y=72
    for n,a in NAV:
        if a and not admin: continue
        if n==active: s.rect(8,y-16,174,28,'#EAF2FF','#EAF2FF',5)
        s.t(20,y+2,n+('  (admin)' if a else ''),12,n==active,BLUE if n==active else '#24292F'); y+=34
    s.t(210,84,title,20,True); return s
SCREENS={}
def screen(name):
    def deco(f): SCREENS[name]=f; return f
    return deco

@screen('01_Login')
def _():
    s=S(); s.rect(0,0,W,H,'#232F3E','#232F3E',0); s.rect(300,100,300,340,'#fff','#fff',8)
    s.t(450,150,'QuestionPilot',22,True,'#232F3E','middle'); s.t(450,172,'Answer security questionnaires in minutes',11,False,GREY,'middle')
    s.inp(325,205,250,'Email','name@company.com'); s.inp(325,265,250,'Password','••••••••')
    s.btn(325,320,250,'Sign in'); s.t(450,385,'Accounts are created by your administrator',10,False,GREY,'middle')
    s.t(450,410,'Error area: "Incorrect email or password"',10,False,RED,'middle'); s.num(310,215,1); s.num(310,275,2); s.num(310,334,3); return s
@screen('02_Set_New_Password')
def _():
    s=S(); s.rect(0,0,W,H,'#232F3E','#232F3E',0); s.rect(300,80,300,380,'#fff','#fff',8)
    s.t(450,125,'Set your new password',17,True,'#232F3E','middle'); s.t(450,146,'First sign-in with a temporary password',11,False,GREY,'middle')
    s.inp(325,180,250,'New password','••••••••••••'); s.inp(325,240,250,'Repeat password','••••••••••••')
    s.t(325,292,'Rules: 12+ characters, upper, lower, digit, symbol',10,False,GREY); s.rect(325,300,250,6,'#E1E4E8','#E1E4E8',3); s.rect(325,300,150,6,GREEN,GREEN,3)
    s.btn(325,330,250,'Save and continue'); s.num(310,190,1); s.num(310,250,2); s.num(310,344,3); return s
@screen('03_Dashboard')
def _():
    s=shell('Dashboard','Dashboard')
    for i,(a,b,c) in enumerate([('Questionnaires this month','12',BLUE),('Answers auto-approved','78%',GREEN),('Hours saved','41.5',PURPLE),('Open tasks','7',ORANGE)]):
        x=210+i*172; s.rect(x,104,160,78,'#fff'); s.t(x+12,128,a,11,False,GREY); s.t(x+12,166,b,26,True,c)
    s.rect(210,198,420,200,'#fff'); s.t(224,220,'Answers per day (last 30 days)',12,True)
    import random; random.seed(3)
    for i in range(30): h=20+random.randint(10,120); s.rect(226+i*13,380-h,9,h,'#9EC5FF','#9EC5FF',1)
    s.rect(642,198,238,200,'#fff'); s.t(656,220,'Attention needed',12,True)
    s.badge(656,236,'3 outdated answers',RED); s.badge(656,266,'4 reviews waiting',ORANGE); s.badge(656,296,'1 failed questionnaire',GREY)
    s.t(656,340,'Click an item to open it',10,False,GREY)
    s.rect(210,412,670,120,'#fff'); s.t(224,434,'Recent questionnaires',12,True)
    s.t(224,460,'Acme Corp security review   ·   IN_REVIEW   ·   42 / 60 answered',11); s.t(224,484,'Beta Bank RFP   ·   COMPLETED   ·   88 / 88 answered',11)
    s.num(222,110,1); s.num(642,110,2); s.num(222,204,3); s.num(654,204,4); return s
@screen('04_Questionnaires')
def _():
    s=shell('Questionnaires','Questionnaires'); s.btn(740,66,140,'+ New questionnaire')
    s.inp(210,110,220,'Search','name…',28)
    s.table([('Name',230),('Owner',130),('Status',110),('Progress',100),('Created',90)],[
     ['Acme Corp security review','Dana Levi',('IN_REVIEW',ORANGE),'42 / 60','Dec 02'],
     ['Beta Bank RFP','Omer Katz',('COMPLETED',GREEN),'88 / 88','Nov 28'],
     ['Gamma Health HECVAT','Dana Levi',('PROCESSING',BLUE),'12 / 140','Dec 04'],
     ['Delta Retail vendor form','Noa Bar',('FAILED',RED),'0 / 35','Nov 25']],34,28)
    s.t(210,330,'Row click opens the questionnaire. FAILED rows show a "Restart" action; admins and owners can delete.',11,False,GREY)
    s.num(722,80,1); s.num(198,122,2); s.num(198,172,3); return s
@screen('05_New_Questionnaire')
def _():
    s=shell('New questionnaire','Questionnaires')
    for i,l in enumerate(['1 Upload','2 Map columns','3 Start']):
        s.rect(210+i*150,100,140,26,BLUE if i==1 else '#fff',BLUE if i==1 else '#C5CCD3',13); s.t(280+i*150,117,l,11,True,'#fff' if i==1 else GREY,'middle')
    s.inp(210,160,240,'Name','Acme Corp security review'); s.t(480,150,'Sheet',11,False,GREY); s.rect(480,160,160,30,'#fff','#8C959F',4); s.t(490,180,'Security  ▾',12)
    s.t(660,150,'Header row',11,False,GREY); s.rect(660,160,80,30,'#fff','#8C959F',4); s.t(670,180,'1  ▾',12)
    s.rect(210,215,670,170,'#fff'); s.t(222,235,'Preview of first rows (proposed automatically)',11,True)
    s.rect(222,246,300,120,'#FFF8E1','#D9730D',2); s.t(230,262,'Question column  (B)',10,True,ORANGE)
    s.rect(530,246,170,120,'#E8F7EC','#2DA44E',2); s.t(538,262,'Answer column  (C)',10,True,GREEN)
    for i,q in enumerate(['Do you encrypt data at rest?','Is MFA enforced for admins?','Describe your incident process.','Where is data hosted?']): s.t(230,284+i*20,q,11)
    s.t(222,408,'Accepted: .xlsx up to 5 MB. Error example: "No text found in column B".',11,False,RED)
    s.btn(780,430,100,'Start'); s.btn(670,430,100,'Back',False); s.num(198,172,1); s.num(466,172,2); s.num(212,225,3); s.num(764,444,4); return s
@screen('06_Questionnaire_Detail')
def _():
    s=shell('Acme Corp security review','Questionnaires'); s.badge(500,70,'IN_REVIEW',ORANGE); s.btn(780,66,100,'Export .xlsx',False)
    s.rect(210,98,670,14,'#E1E4E8','#E1E4E8',7); s.rect(210,98,470,14,GREEN,GREEN,7); s.t(210,132,'42 of 60 done  ·  31 auto-approved  ·  11 reviewed  ·  18 waiting for review',11,False,GREY)
    s.t(560,132,'Filter: All ▾   Category ▾',11,False,BLUE)
    s.table([('#',34),('Question',230),('Answer (preview)',230),('Conf.',60),('Status',110)],[
      ['1','Do you encrypt data at rest?','Yes, AES-256 via KMS for all…','0.93',('AUTO',GREEN)],
      ['2','Is MFA enforced for admins?','Yes, MFA is mandatory for…','0.88',('AUTO',GREEN)],
      ['3','Describe incident response','Our IR plan defines four…','0.61',('REVIEW',ORANGE)],
      ['4','Data residency?','Hosted in AWS us-east-1…','0.91',('APPROVED',BLUE)]],36,28)
    s.t(210,340,'Row click opens a side panel (below): full answer, sources, edit and approve.',11,False,GREY)
    s.rect(210,360,670,160,'#fff','#1F6FEB'); s.t(224,382,'Row 3 · Describe incident response',12,True); s.t(224,404,'Draft: Our incident response plan defines four phases …',11)
    s.t(224,426,'Sources: Security_Policy.pdf v3 p.12   ·   IR_Runbook.docx v1 p.2',11,False,BLUE)
    s.btn(224,448,90,'Approve'); s.btn(322,448,70,'Edit',False); s.btn(400,448,100,'Reassign',False)
    s.num(200,105,1); s.num(764,80,2); s.num(548,126,3); s.num(198,172,4); s.num(214,372,5); return s
@screen('07_My_Tasks')
def _():
    s=shell('My tasks','My tasks',user='Omer Katz (user)'); s.t(210,112,'Show:  [ Open ]  Done  All          Type: All ▾',11,False,BLUE)
    s.table([('Type',100),('Question',250),('From',170),('Conf.',60),('Created',90)],[
     [('REVIEW',ORANGE),'Describe incident response','Acme Corp review','0.61','Dec 04'],
     [('REVIEW',ORANGE),'Do you pen-test annually?','Acme Corp review','0.55','Dec 04'],
     [('REVALIDATE',RED),'Retention period for logs?','Library · Security_Policy v4','—','Dec 03'],
     [('REVIEW',ORANGE),'Subprocessor list?','Gamma HECVAT','0.70','Dec 02']],36,28)
    s.t(210,330,'Admins also see a "Show all users" switch. Row click opens the task.',11,False,GREY); s.num(198,118,1); s.num(198,172,2); return s
@screen('08_Review_Task')
def _():
    s=shell('Review: Describe incident response','My tasks',user='Omer Katz (user)'); s.badge(640,70,'REVIEW',ORANGE); s.t(710,84,'Confidence 0.61',12,True)
    s.rect(210,100,420,300,'#fff'); s.t(224,122,'Question',11,True,GREY); s.t(224,142,'Describe your incident response process.',12)
    s.t(224,172,'Proposed answer (editable)',11,True,GREY); s.rect(224,180,392,130,'#FAFBFC','#8C959F',4)
    for i,l in enumerate(['Our incident response plan defines four phases:','detection, containment, eradication and recovery.','Incidents are triaged within 1 hour …']): s.t(234,202+i*20,l,11)
    s.rect(644,100,236,300,'#fff'); s.t(656,122,'Sources used',11,True,GREY)
    for i,(a,b) in enumerate([('Security_Policy.pdf v3','p.12  ·  sim 0.82'),('IR_Runbook.docx v1','p.2  ·  sim 0.77'),('ISO27001_SoA.pdf v2','p.5  ·  sim 0.64')]):
        s.rect(656,134+i*58,212,50,'#F6F8FA'); s.t(664,154+i*58,a,11,True); s.t(664,172+i*58,b,10,False,GREY)
    s.t(656,320,'LLM support score: 0.55',11); s.t(656,340,'Category: security',11)
    s.btn(224,340,90,'Approve'); s.btn(322,340,110,'Save edit',False); s.btn(440,340,100,'Reassign ▾',False)
    s.t(224,424,'Approving stores the answer in the library (visible to everyone) and updates the questionnaire.',11,False,GREY)
    s.num(212,132,1); s.num(212,182,2); s.num(656,112,3); s.num(236,354,4); return s
@screen('09_Revalidate_Task')
def _():
    s=shell('Re-validate: Retention period for logs?','My tasks',user='Omer Katz (user)'); s.badge(640,70,'REVALIDATE',RED)
    s.rect(210,100,670,40,'#FFF1F0','#CF222E'); s.t(224,125,'Source changed: Security_Policy.pdf v3 → v4 on Dec 03. This answer may be wrong.',12,True,RED)
    s.rect(210,154,325,220,'#fff'); s.t(224,176,'Current library answer',12,True,GREY); s.t(224,200,'Logs are retained for 90 days.',12)
    s.t(224,226,'Based on: Security_Policy.pdf v3 p.8',10,False,GREY)
    s.rect(555,154,325,220,'#fff','#2DA44E'); s.t(569,176,'Suggested new answer',12,True,GREEN); s.t(569,200,'Logs are retained for 180 days.',12)
    s.t(569,226,'Based on: Security_Policy.pdf v4 p.8',10,False,GREY); s.t(569,250,'Changed text: "90" → "180"',10,False,ORANGE)
    s.btn(210,392,130,'Approve new'); s.btn(350,392,110,'Keep old',False); s.btn(470,392,110,'Retire',False)
    s.t(210,448,'Approve new: library updated, status CURRENT. Keep old: confirmed still valid. Retire: never reused.',11,False,GREY)
    s.num(222,108,1); s.num(222,160,2); s.num(567,160,3); s.num(224,406,4); return s
@screen('10_Answer_Library')
def _():
    s=shell('Answer library','Answer library'); s.inp(210,106,330,'Search (semantic)','e.g. do you encrypt backups?',30); s.btn(550,106,70,'Search'); s.t(640,126,'Status: All ▾   Category: All ▾',11,False,BLUE)
    s.table([('Question',270),('Category',90),('Status',100),('Used',60),('Updated',90)],[
     ['Do you encrypt data at rest?','security',('CURRENT',GREEN),'14','Nov 30'],
     ['Retention period for logs?','security',('OUTDATED',RED),'9','Dec 03'],
     ['Where is customer data hosted?','infrastructure',('CURRENT',GREEN),'11','Nov 21'],
     ['Do you have a DPO?','privacy',('RETIRED',GREY),'2','Oct 02']],36,28)
    s.t(210,340,'Row click: full answer and source documents. Admin sees a "Retire" button. Outdated rows link to their task.',11,False,GREY)
    s.num(198,120,1); s.num(198,185,2); return s
@screen('11_Documents')
def _():
    s=shell('Knowledge documents','Documents'); s.rect(210,98,670,70,'#fff','#1F6FEB',6,1,'6 4'); s.t(545,128,'Drop a file here or click to upload',13,True,BLUE,'middle'); s.t(545,150,'PDF, DOCX, TXT, MD  ·  max 20 MB  ·  same filename = new version',10,False,GREY,'middle')
    s.table([('Filename',230),('Version',70),('Status',100),('Chunks',70),('Uploaded',100),('Answers affected',90)],[
     ['Security_Policy.pdf','v4',('ACTIVE',GREEN),'48','Dec 03','9 outdated'],
     ['IR_Runbook.docx','v1',('ACTIVE',GREEN),'22','Nov 12','—'],
     ['ISO27001_SoA.pdf','v2',('PROCESSING',BLUE),'…','Dec 04','—'],
     ['Old_DR_Plan.pdf','v1',('FAILED',RED),'0','Nov 02','—']],36,28)
    s.t(210,372,'Row click: version history. Delete flags every answer that relied on the file. Error text shown for FAILED.',11,False,GREY)
    s.num(222,106,1); s.num(198,222,2); s.num(840,226,3); return s
@screen('12_Users')
def _():
    s=shell('Users','Users'); s.btn(760,66,120,'+ Add user')
    s.table([('Name',150),('Email',200),('Role',70),('Expertise',150),('Active',60),('',0)],[
     ['Dana Levi','dana@acme.io',('admin',PURPLE),'—',('yes',GREEN)],['Omer Katz','omer@acme.io',('user',BLUE),'security, infrastructure',('yes',GREEN)],
     ['Noa Bar','noa@acme.io',('user',BLUE),'legal, privacy',('yes',GREEN)],['Eli Mor','eli@acme.io',('user',BLUE),'hr, general',('no',GREY)]],36,28)
    s.rect(210,330,670,170,'#fff','#1F6FEB'); s.t(224,352,'Add user (dialog)',12,True)
    s.inp(224,378,200,'Name','Full name'); s.inp(436,378,200,'Email','name@company.com'); s.t(648,372,'Role',11,False,GREY); s.rect(648,378,100,30,'#fff','#8C959F',4); s.t(658,398,'user  ▾',12)
    s.t(224,436,'Expertise:  ☑ security  ☐ privacy  ☑ infrastructure  ☐ legal  ☐ hr  ☐ general',11); s.btn(224,456,170,'Create + show password')
    s.t(408,474,'The temporary password is shown once, then must be changed.',10,False,GREY); s.num(742,80,1); s.num(198,185,2); s.num(212,364,3); return s
@screen('13_Settings')
def _():
    s=shell('Settings','Settings')
    s.rect(210,98,670,170,'#fff'); s.t(224,120,'Confidence and reuse',12,True)
    s.t(224,148,'Auto-approve threshold',11); s.rect(400,134,260,6,'#E1E4E8','#E1E4E8',3); s.rect(400,134,208,6,BLUE,BLUE,3); s.t(680,142,'0.80',12,True)
    s.t(224,184,'Reuse similarity (library)',11); s.rect(400,170,260,6,'#E1E4E8','#E1E4E8',3); s.rect(400,170,240,6,BLUE,BLUE,3); s.t(680,178,'0.93',12,True)
    s.inp(224,218,150,'Minutes per answer, manual','15',28); s.inp(400,218,150,'Minutes per review','3',28)
    s.rect(210,282,670,190,'#fff'); s.t(224,304,'Reviewer routing (category → expertise)',12,True)
    for i,(c,x) in enumerate([('security','security'),('privacy','privacy, legal'),('infrastructure','infrastructure'),('legal','legal'),('hr','hr'),('general','any')]):
        s.t(224+(i%3)*220,332+(i//3)*52,c,11,False,GREY); s.rect(224+(i%3)*220,338+(i//3)*52,200,28,'#fff','#8C959F',4); s.t(232+(i%3)*220,357+(i//3)*52,x,11)
    s.btn(780,490,100,'Save'); s.num(222,106,1) if False else None; s.num(198,148,1); s.num(198,232,2); s.num(212,292,3); s.num(764,504,4); return s

if __name__=='__main__':
    import os
    for n,f in SCREENS.items():
        s=f(); open(f'{n}.svg','w').write(s.svg())
    print(len(SCREENS))
