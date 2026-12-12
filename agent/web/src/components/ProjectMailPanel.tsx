import {useEffect,useState} from 'react';
import {api,type MailPage,type SourceMail} from '../lib/api';
import {agentPath} from '../lib/agentRoutes';
import {useDebouncedValue} from '../hooks/useDebouncedValue';
import {AsyncDownloadLink} from './AsyncDownloadLink';
import {Pagination} from './IdentityPickers';
import {MessageContent} from './MessageContent';
import {EmptyState,ErrorState,LoadingState} from './Ui';

type MailDetail = {
  id:string; project_id:string; type:string; status:string; author?:string; sender?:string; received_at?:string;
  metadata?:SourceMail['metadata']; artifacts?:{kind:string;text:string}[];
  body_html?:string; inline_images?:Record<string,string>; attachments?:{index:number;filename:string}[];
};
const mailDate = (date:string|null|undefined) => date ? new Date(date).toLocaleDateString('fr-FR') : '';

export function ProjectMailPanel({projectId,active,itemId,onSelect}: {
  projectId?:string|null;active:boolean;itemId?:string;onSelect:(id?:string)=>void;
}) {
  const [query,setQuery] = useState('');
  const search = useDebouncedValue(query);
  const [offset,setOffset] = useState(0);
  const [page,setPage] = useState<MailPage<SourceMail>|null>(null);
  const [loading,setLoading] = useState(false);
  const [error,setError] = useState('');
  const [retry,setRetry] = useState(0);
  const [detail,setDetail] = useState<MailDetail|null>(null);
  const [detailError,setDetailError] = useState('');
  const [detailRetry,setDetailRetry] = useState(0);

  useEffect(()=>{
    if (!active || !projectId) return;
    const request = new AbortController();
    setLoading(true);
    setError('');
    void api.classifiedMailPage(offset,search,'newest',projectId,request.signal).then(result=>{
      if (!request.signal.aborted) setPage({...result,rows:result.rows.filter(mail=>mail.project_id===projectId)});
    }).catch(()=>{if (!request.signal.aborted) setError('Impossible de charger les mails du projet.');})
      .finally(()=>{if (!request.signal.aborted) setLoading(false);});
    return ()=>request.abort();
  },[active,projectId,offset,search,retry]);

  useEffect(()=>{
    if (!active || !projectId || !itemId) return;
    const request = new AbortController();
    setDetail(null);
    setDetailError('');
    void api.brainSourceDetail(itemId,request.signal).then((mail:MailDetail)=>{
      if (request.signal.aborted) return;
      if (mail.id !== itemId || mail.project_id !== projectId || mail.type !== 'email' || mail.status !== 'resolved') {
        setDetailError('Ce mail n’est plus rattaché à ce projet.');
        return;
      }
      setDetail(mail);
    }).catch(()=>{if (!request.signal.aborted) setDetailError('Impossible d’ouvrir ce mail.');});
    return ()=>request.abort();
  },[active,projectId,itemId,detailRetry]);

  if (!projectId) return <EmptyState title="Aucun mail lié" detail="Les mails apparaissent ici après leur classement dans ce projet."/>;
  const mail = detail?.id===itemId && detail?.project_id===projectId ? detail : null;
  const body = mail?.body_html || mail?.artifacts?.find(row=>row.kind==='body_text')?.text;
  return <section aria-label="Mails liés au projet" className="project-mail">
    <div className="project-mail-columns">
      <div>
        <label>Rechercher un mail<input className="input" type="search" value={query} onChange={event=>{setQuery(event.target.value);setOffset(0);}} maxLength={500}/></label>
        {error && <ErrorState message={error} retry={()=>setRetry(value=>value+1)}/>}
        {loading && <LoadingState label="Chargement des mails"/>}
        {page && <><ul className="project-mail-list">{page.rows.map(row=><li key={row.source_id}>
          <button type="button" className="button secondary" aria-pressed={itemId===row.source_id} onClick={()=>onSelect(row.source_id)}>
            <strong>{row.metadata?.subject || 'Sans objet'}</strong>
            <span>{[row.author,mailDate(row.received_at)].filter(Boolean).join(' · ')}</span>
          </button>
        </li>)}</ul>
          {!page.rows.length && !loading && <p>{search?'Aucun mail ne correspond.':'Aucun mail n’est rattaché à ce projet.'}</p>}
          <Pagination offset={page.offset} limit={page.limit} total={page.total} onChange={setOffset} disabled={loading}/>
        </>}
      </div>
      {itemId && <article className="card project-mail-reader" aria-label="Lecture du mail">
        <div><button type="button" className="button secondary sm" onClick={()=>onSelect(undefined)}>Fermer le mail</button></div>
        {detailError ? <ErrorState message={detailError} retry={()=>setDetailRetry(value=>value+1)}/>
          : !mail ? <LoadingState label="Ouverture du mail"/>
          : <><h3>{mail.metadata?.subject || 'Sans objet'}</h3>
            <p>{[mail.sender || mail.author,mailDate(mail.received_at)].filter(Boolean).join(' · ')}</p>
            {body ? <MessageContent text={body} inlineImages={mail.inline_images}/> : <p>Aucun texte extrait de ce mail.</p>}
            <AsyncDownloadLink href={agentPath(`/v1/sources/${encodeURIComponent(mail.id)}/raw`)} filename="mail-original.eml">Télécharger le mail original</AsyncDownloadLink>
            {!!mail.attachments?.length && <ul aria-label="Pièces jointes">{mail.attachments.map(attachment=><li key={attachment.index}>
              <AsyncDownloadLink href={agentPath(`/v1/sources/${encodeURIComponent(mail.id)}/attachments/${attachment.index}?download=true`)} filename={attachment.filename}>{attachment.filename}</AsyncDownloadLink>
            </li>)}</ul>}
          </>}
      </article>}
    </div>
  </section>;
}
