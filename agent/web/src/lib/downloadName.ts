function basename(value:unknown):string {
  return typeof value==='string'
    ? (value.split(/[\\/]/).pop()||'').replace(/[\x00-\x1f\x7f<>:"|?*\u202a-\u202e\u2066-\u2069]/g,'_').trim().replace(/[. ]+$/,'')
    : '';
}

export function safeDownloadName(value:unknown,fallback='fichier-agent'):string {
  const name=basename(value)||basename(fallback)||'fichier-agent';
  return /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(name)?'_'+name:name;
}
