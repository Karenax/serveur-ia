import '../../../../client-qwen/project-reply.js';

export type CitationTarget = {source_id?: string | null; source_url?: string; audio_url?: string | null; locator?: Record<string, unknown>};
type NoteVersionIdentity = {projectId: string; noteId: string; versionId: string};
type StagedNoteVersionIdentity = {sessionId: string; versionId: string};
type VersionUrl = string | null | undefined;

declare global {
  var kiaraProjectCitations: {
    noteVersionUrl: (project: string, note: string, version: string) => string;
    isNoteVersionUrl: (url: VersionUrl) => boolean;
    noteVersionIdentity: (url: VersionUrl) => NoteVersionIdentity | null;
    stagedNoteVersionIdentity: (url: VersionUrl) => StagedNoteVersionIdentity | null;
    citationSourceUrl: (citation: CitationTarget) => string | null;
    citationReaderUrl: (citation: CitationTarget) => string | null;
    citationAudioUrl: (citation: CitationTarget) => string | null;
    citationLocatorText: (locator: Record<string, unknown>, separator?: string) => string;
  };
}

export const { noteVersionUrl, isNoteVersionUrl, noteVersionIdentity, stagedNoteVersionIdentity, citationSourceUrl, citationReaderUrl, citationAudioUrl, citationLocatorText } = globalThis.kiaraProjectCitations;
