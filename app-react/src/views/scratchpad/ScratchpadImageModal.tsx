import React from 'react';
import { X } from 'lucide-react';
import { getAssetUrl } from '../../services/api';

interface ScratchpadImageModalProps {
  previewImage: string | null;
  onClose: () => void;
}

export const ScratchpadImageModal: React.FC<ScratchpadImageModalProps> = ({
  previewImage,
  onClose,
}) => {
  if (!previewImage) return null;
  return (
    <div
      className="fixed inset-0 z-50 bg-slate-900/70 backdrop-blur-xs flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-2xl shadow-2xl max-w-2xl w-full overflow-hidden border border-slate-200"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between">
          <span className="text-xs font-mono font-bold text-slate-800">{previewImage}</span>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-4 bg-slate-50 flex items-center justify-center max-h-[70vh] overflow-auto">
          <img
            src={getAssetUrl(previewImage)}
            alt={previewImage}
            className="max-w-full max-h-[62vh] object-contain rounded-lg"
          />
        </div>
      </div>
    </div>
  );
};
