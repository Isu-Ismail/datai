import React, { useEffect, useRef } from 'react';
import { ArrowUp, FileText, Image as ImageIcon, Paperclip, Square, X } from 'lucide-react';
import type { ChatAttachment } from '../../services/api';

const MAX_TEXTAREA_HEIGHT = 208; // ~10 lines (20px line-height * 10 + 8px vertical padding)

interface AiComposerProps {
  input: string;
  loading: boolean;
  uploadingAtt: boolean;
  attachments: ChatAttachment[];
  attInputRef: React.RefObject<HTMLInputElement | null>;
  onInputChange: (value: string) => void;
  onAttachmentPick: (e: React.ChangeEvent<HTMLInputElement>) => void;
  onRemoveAttachment: (id: string) => void;
  onSend: () => void;
  onStop?: () => void;
}

export const AiComposer: React.FC<AiComposerProps> = ({
  input,
  loading,
  uploadingAtt,
  attachments,
  attInputRef,
  onInputChange,
  onAttachmentPick,
  onRemoveAttachment,
  onSend,
  onStop,
}) => {
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    const nextHeight = Math.min(el.scrollHeight, MAX_TEXTAREA_HEIGHT);
    el.style.height = `${nextHeight}px`;
    el.style.overflowY = el.scrollHeight > MAX_TEXTAREA_HEIGHT ? 'auto' : 'hidden';
  }, [input]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      onSend();
    }
  };

  return (
    <div className="shrink-0 px-3 pb-3 pt-1.5 bg-white z-10">
      {attachments.length > 0 && (
        <div className="mb-1.5 flex flex-wrap gap-1.5">
          {attachments.map((att) => (
            <span
              key={att.id}
              className="inline-flex items-center gap-1 rounded-full border border-blue-200 bg-blue-50 px-2.5 py-0.5 text-[11px] font-medium text-blue-800"
            >
              {att.kind === 'image' ? (
                <ImageIcon className="h-3 w-3 text-blue-600" />
              ) : (
                <FileText className="h-3 w-3 text-blue-600" />
              )}
              <span className="max-w-[140px] truncate">{att.filename}</span>
              <button
                type="button"
                onClick={() => onRemoveAttachment(att.id)}
                className="rounded-full p-0.5 hover:bg-blue-200/60 cursor-pointer"
              >
                <X className="h-2.5 w-2.5" />
              </button>
            </span>
          ))}
        </div>
      )}

      <input
        ref={attInputRef}
        type="file"
        multiple
        accept=".png,.jpg,.jpeg,.webp,.gif,.csv,.xlsx,.xls,.pdf,.docx,.txt,.md,.json"
        onChange={onAttachmentPick}
        className="hidden"
      />

      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSend();
        }}
        className="flex items-end gap-1.5 bg-slate-50/80 hover:bg-white focus-within:bg-white border border-slate-200 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-500/10 rounded-2xl px-2.5 py-1.5 transition-all shadow-xs"
      >
        <button
          type="button"
          disabled={loading || uploadingAtt}
          onClick={() => attInputRef.current?.click()}
          title="Attach image, Excel, CSV, PDF, or Word file"
          className="w-7 h-7 shrink-0 rounded-full text-slate-400 hover:text-slate-700 hover:bg-slate-200/60 flex items-center justify-center transition-colors cursor-pointer disabled:opacity-50"
        >
          <Paperclip className="w-3.5 h-3.5" />
        </button>

        <textarea
          ref={textareaRef}
          value={input}
          onChange={(e) => onInputChange(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={uploadingAtt ? 'Uploading attachment...' : 'Ask anything about your data...'}
          disabled={loading}
          rows={1}
          style={{ maxHeight: `${MAX_TEXTAREA_HEIGHT}px` }}
          className="flex-1 bg-transparent text-xs text-slate-900 placeholder-slate-400 focus:outline-none resize-none leading-5 py-1"
        />

        {loading ? (
          <button
            type="button"
            onClick={onStop}
            className="w-7 h-7 shrink-0 rounded-full bg-rose-600 hover:bg-rose-700 text-white flex items-center justify-center transition-colors cursor-pointer"
            title="Stop generating"
          >
            <Square className="w-3 h-3 fill-current" />
          </button>
        ) : (
          <button
            type="submit"
            disabled={!input.trim() && attachments.length === 0}
            className="w-7 h-7 shrink-0 rounded-full bg-blue-600 hover:bg-blue-700 disabled:bg-slate-200 text-white disabled:text-slate-400 flex items-center justify-center transition-colors cursor-pointer disabled:cursor-not-allowed"
            title="Send (Enter)"
          >
            <ArrowUp className="w-3.5 h-3.5" />
          </button>
        )}
      </form>
    </div>
  );
};
