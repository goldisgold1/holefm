import { DatabaseSync } from 'node:sqlite';
import {nativeRecordWrite,nativeTransaction} from './production-native-writers.mjs';
import {mkdirSync} from 'node:fs';
import {dirname} from 'node:path';
import {randomUUID} from 'node:crypto';

export class Store {
  db:DatabaseSync;
  constructor(path:string){
    if(path!==':memory:')mkdirSync(dirname(path),{recursive:true});
    this.db=new DatabaseSync(path);
    this.db.exec(`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;
      CREATE TABLE IF NOT EXISTS records(kind TEXT NOT NULL,id TEXT NOT NULL,creator_id TEXT NOT NULL,data TEXT NOT NULL,updated_at INTEGER NOT NULL,PRIMARY KEY(kind,id));
      CREATE INDEX IF NOT EXISTS by_creator ON records(kind,creator_id);
      CREATE INDEX IF NOT EXISTS by_status ON records(kind,json_extract(data,'$.status'));
      CREATE INDEX IF NOT EXISTS by_created ON records(kind,json_extract(data,'$.createdAt'));
      CREATE INDEX IF NOT EXISTS by_conversation ON records(kind,json_extract(data,'$.conversationId'));
      CREATE INDEX IF NOT EXISTS by_channel ON records(kind,json_extract(data,'$.platform.channelUrl'));
      CREATE TABLE IF NOT EXISTS events(conversation_id TEXT NOT NULL,event_id TEXT NOT NULL,message_id TEXT NOT NULL,PRIMARY KEY(conversation_id,event_id));
      CREATE TABLE IF NOT EXISTS schema_versions(version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL);
      INSERT OR IGNORE INTO schema_versions VALUES(1,strftime('%s','now')*1000);`);
  }
  get<T>(kind:string,id:string):T|undefined {const row=this.db.prepare('SELECT data FROM records WHERE kind=? AND id=?').get(kind,id) as {data:string}|undefined;return row?JSON.parse(row.data):undefined;}
  all<T>(kind:string,creatorId?:string):T[]{const rows=creatorId===undefined?this.db.prepare('SELECT data FROM records WHERE kind=? ORDER BY updated_at,id').all(kind):this.db.prepare('SELECT data FROM records WHERE kind=? AND creator_id=? ORDER BY updated_at,id').all(kind,creatorId);return rows.map(row=>JSON.parse(String(row.data)));}
  put(kind:string,id:string,data:unknown,creatorId=''){return nativeRecordWrite(this,kind,id,()=>{this.db.prepare('INSERT INTO records VALUES(?,?,?,?,?) ON CONFLICT(kind,id) DO UPDATE SET creator_id=excluded.creator_id,data=excluded.data,updated_at=excluded.updated_at').run(kind,id,creatorId,JSON.stringify(data),Date.now());return data;});}
  /** Records of one kind whose status is one of these (the status index; QA 2026-10-13: reading every job twice a second to find
   *  the few still running held the server at 98% CPU with 2,776 jobs, so a 2 s AI answer waited about 30 s to be read). */
  byStatus<T>(kind:string,statuses:string[]):T[]{if(!statuses.length)return [];const rows=this.db.prepare(`SELECT data FROM records WHERE kind=? AND json_extract(data,'$.status') IN (${statuses.map(()=>'?').join(',')}) ORDER BY updated_at,id`).all(kind,...statuses) as {data:string}[];return rows.map(r=>JSON.parse(r.data));}
  /** One conversation's records of a kind (its messages, jobs), through the conversation index. */
  byConversation<T>(kind:string,conversationId:string):T[]{const rows=this.db.prepare(`SELECT data FROM records WHERE kind=? AND json_extract(data,'$.conversationId')=? ORDER BY updated_at,id`).all(kind,conversationId) as {data:string}[];return rows.map(r=>JSON.parse(r.data));}
  /** Conversations on one platform chat (Stacked channel), through the channel index. */
  byChannel<T>(channelUrl:string):T[]{const rows=this.db.prepare(`SELECT data FROM records WHERE kind='conversation' AND json_extract(data,'$.platform.channelUrl')=? ORDER BY updated_at,id`).all(channelUrl) as {data:string}[];return rows.map(r=>JSON.parse(r.data));}
  /** The newest records of a kind for one creator (most recent first). */
  latest<T>(kind:string,creatorId:string,limit:number):T[]{const rows=this.db.prepare('SELECT data FROM records WHERE kind=? AND creator_id=? ORDER BY updated_at DESC,id DESC LIMIT ?').all(kind,creatorId,limit) as {data:string}[];return rows.map(r=>JSON.parse(r.data));}
  /** Records of these kinds created at or after a time (the createdAt index). */
  createdSince<T>(kinds:string[],from:number):T[]{const rows=this.db.prepare(`SELECT data FROM records WHERE kind IN (${kinds.map(()=>'?').join(',')}) AND json_extract(data,'$.createdAt')>=?`).all(...kinds,from) as {data:string}[];return rows.map(r=>JSON.parse(r.data));}
  /** The sum of a numeric field over records of these kinds, added up inside SQLite. */
  sumOf(kinds:string[],field:'cost'):number{const row=this.db.prepare(`SELECT total(json_extract(data,'$.${field}')) AS t FROM records WHERE kind IN (${kinds.map(()=>'?').join(',')})`).get(...kinds) as {t:number};return Number(row?.t??0);}
  remove(kind:string,id:string){return nativeRecordWrite(this,kind,id,()=>{this.db.prepare('DELETE FROM records WHERE kind=? AND id=?').run(kind,id);});}
  transaction<T>(fn:()=>T):T{return nativeTransaction(this,()=>{this.db.exec('BEGIN IMMEDIATE');try{const value=fn();this.db.exec('COMMIT');return value;}catch(err){this.db.exec('ROLLBACK');throw err;}});}
  event(conversationId:string,eventId:string):string|undefined{return (this.db.prepare('SELECT message_id FROM events WHERE conversation_id=? AND event_id=?').get(conversationId,eventId) as {message_id:string}|undefined)?.message_id;}
  addEvent(conversationId:string,eventId:string,messageId:string){this.db.prepare('INSERT INTO events VALUES(?,?,?)').run(conversationId,eventId,messageId);}
  audit(action:string,details:Record<string,unknown>={},creatorId=''){const id=randomUUID();this.put('audit',id,{id,action,at:Date.now(),...details},creatorId);}
  close(){this.db.close();}
}
