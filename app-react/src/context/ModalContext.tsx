import React, { createContext, useContext, useState, useRef, useEffect, useCallback } from 'react';
import { AlertTriangle, AlertCircle, Info, CheckCircle2, X } from 'lucide-react';

export type ModalType = 'danger' | 'warning' | 'error' | 'info' | 'success';

export interface AlertOptions {
  title?: string;
  message: string;
  type?: ModalType;
  confirmText?: string;
  onConfirm?: () => void;
}

export interface ConfirmOptions {
  title?: string;
  message: string;
  type?: 'danger' | 'warning' | 'info';
  confirmText?: string;
  cancelText?: string;
  onConfirm: () => void | Promise<void>;
  onCancel?: () => void;
}

interface ModalContextType {
  showAlert: (options: AlertOptions | string) => void;
  showConfirm: (options: ConfirmOptions) => void;
  closeModal: () => void;
}

const ModalContext = createContext<ModalContextType | null>(null);

export const useModal = (): ModalContextType => {
  const context = useContext(ModalContext);
  if (!context) {
    throw new Error('useModal must be used within a ModalProvider');
  }
  return context;
};

interface ModalState {
  isOpen: boolean;
  isConfirm: boolean;
  title: string;
  message: string;
  type: ModalType;
  confirmText: string;
  cancelText: string;
  onConfirm?: () => void | Promise<void>;
  onCancel?: () => void;
  loading?: boolean;
}

const defaultState: ModalState = {
  isOpen: false,
  isConfirm: false,
  title: '',
  message: '',
  type: 'info',
  confirmText: 'OK',
  cancelText: 'Cancel',
};

export const ModalProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [modalState, setModalState] = useState<ModalState>(defaultState);
  const dialogRef = useRef<HTMLDialogElement>(null);

  const closeModal = useCallback(() => {
    if (dialogRef.current?.open) {
      dialogRef.current.close();
    }
    setModalState((prev) => ({ ...prev, isOpen: false, loading: false }));
  }, []);

  const showAlert = useCallback((options: AlertOptions | string) => {
    const opts: AlertOptions = typeof options === 'string' ? { message: options } : options;
    setModalState({
      isOpen: true,
      isConfirm: false,
      title: opts.title || (opts.type === 'error' ? 'Notice' : opts.type === 'success' ? 'Success' : 'Information'),
      message: opts.message,
      type: opts.type || 'info',
      confirmText: opts.confirmText || 'Got it',
      cancelText: 'Cancel',
      onConfirm: opts.onConfirm,
    });
  }, []);

  const showConfirm = useCallback((options: ConfirmOptions) => {
    setModalState({
      isOpen: true,
      isConfirm: true,
      title: options.title || 'Please Confirm',
      message: options.message,
      type: options.type || 'danger',
      confirmText: options.confirmText || 'Confirm',
      cancelText: options.cancelText || 'Cancel',
      onConfirm: options.onConfirm,
      onCancel: options.onCancel,
    });
  }, []);

  // Synchronize modal state with native <dialog>
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (modalState.isOpen && !dialog.open) {
      dialog.showModal();
    } else if (!modalState.isOpen && dialog.open) {
      dialog.close();
    }
  }, [modalState.isOpen]);

  // Handle native light-dismiss on backdrop click according to modern web guidance
  const handlePointerDown = (e: React.PointerEvent<HTMLDialogElement>) => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const rect = dialog.getBoundingClientRect();
    const isOutside =
      e.clientX < rect.left ||
      e.clientX > rect.right ||
      e.clientY < rect.top ||
      e.clientY > rect.bottom;

    if (isOutside) {
      if (modalState.isConfirm && modalState.onCancel) {
        modalState.onCancel();
      }
      closeModal();
    }
  };

  const handleConfirmClick = async () => {
    if (modalState.onConfirm) {
      try {
        setModalState((prev) => ({ ...prev, loading: true }));
        await modalState.onConfirm();
      } finally {
        closeModal();
      }
    } else {
      closeModal();
    }
  };

  const handleCancelClick = () => {
    if (modalState.onCancel) {
      modalState.onCancel();
    }
    closeModal();
  };

  const getIcon = () => {
    switch (modalState.type) {
      case 'danger':
        return (
          <div className="w-10 h-10 rounded-xl bg-red-50 border border-red-100 flex items-center justify-center text-red-600 shadow-2xs shrink-0">
            <AlertTriangle className="w-5 h-5" />
          </div>
        );
      case 'warning':
        return (
          <div className="w-10 h-10 rounded-xl bg-amber-50 border border-amber-100 flex items-center justify-center text-amber-600 shadow-2xs shrink-0">
            <AlertCircle className="w-5 h-5" />
          </div>
        );
      case 'error':
        return (
          <div className="w-10 h-10 rounded-xl bg-rose-50 border border-rose-100 flex items-center justify-center text-rose-600 shadow-2xs shrink-0">
            <AlertCircle className="w-5 h-5" />
          </div>
        );
      case 'success':
        return (
          <div className="w-10 h-10 rounded-xl bg-emerald-50 border border-emerald-100 flex items-center justify-center text-emerald-600 shadow-2xs shrink-0">
            <CheckCircle2 className="w-5 h-5" />
          </div>
        );
      case 'info':
      default:
        return (
          <div className="w-10 h-10 rounded-xl bg-blue-50 border border-blue-100 flex items-center justify-center text-blue-600 shadow-2xs shrink-0">
            <Info className="w-5 h-5" />
          </div>
        );
    }
  };

  return (
    <ModalContext.Provider value={{ showAlert, showConfirm, closeModal }}>
      {children}

      {/* Native <dialog> modal overlay following modern web standards */}
      <dialog
        ref={dialogRef}
        onPointerDown={handlePointerDown}
        onCancel={(e) => {
          e.preventDefault();
          handleCancelClick();
        }}
        aria-labelledby="modal-title"
        className="fixed inset-0 m-auto p-0 bg-transparent border-none max-w-md w-[92vw] focus:outline-none z-50 backdrop:bg-slate-900/40 backdrop:backdrop-blur-xs shadow-2xl"
      >
        <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-xl flex flex-col gap-4 animate-in fade-in zoom-in-95 duration-150">
          {/* Header Row */}
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              {getIcon()}
              <div>
                <h3 id="modal-title" className="text-base font-bold text-slate-900 tracking-tight">
                  {modalState.title}
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">datai interactive notification</p>
              </div>
            </div>

            <button
              onClick={handleCancelClick}
              aria-label="Close dialog"
              className="text-slate-400 hover:text-slate-600 p-1 rounded-lg hover:bg-slate-100 transition-colors cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* Body Message */}
          <div className="text-xs text-slate-600 leading-relaxed bg-slate-50 border border-slate-100 rounded-xl p-3.5 whitespace-pre-line font-medium">
            {modalState.message}
          </div>

          {/* Action Footer */}
          <div className="flex items-center justify-end gap-2.5 pt-1">
            {modalState.isConfirm && (
              <button
                type="button"
                autoFocus
                onClick={handleCancelClick}
                disabled={modalState.loading}
                className="bg-white hover:bg-slate-50 text-slate-700 border border-slate-200 text-xs font-semibold px-4 py-2 rounded-xl transition-colors cursor-pointer shadow-2xs disabled:opacity-50"
              >
                {modalState.cancelText}
              </button>
            )}

            <button
              type="button"
              onClick={handleConfirmClick}
              disabled={modalState.loading}
              className={`text-xs font-semibold px-5 py-2 rounded-xl transition-colors cursor-pointer shadow-xs disabled:opacity-50 flex items-center gap-1.5 ${
                modalState.type === 'danger'
                  ? 'bg-rose-600 hover:bg-rose-700 text-white'
                  : 'bg-slate-900 hover:bg-slate-800 text-white'
              }`}
            >
              <span>{modalState.loading ? 'Processing...' : modalState.confirmText}</span>
            </button>
          </div>
        </div>
      </dialog>
    </ModalContext.Provider>
  );
};
