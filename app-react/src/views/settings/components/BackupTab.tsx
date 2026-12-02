import React, { useState } from 'react';
import { Archive, Download } from 'lucide-react';
import { downloadAdminBackupZip } from '../../../services/api';

interface BackupTabProps {
  onNotice: (type: 'ok' | 'err', text: string) => void;
}

export const BackupTab: React.FC<BackupTabProps> = ({ onNotice }) => {
  const [backupBusy, setBackupBusy] = useState(false);

  const handleDownloadBackup = async () => {
    setBackupBusy(true);
    try {
      const { blob, filename } = await downloadAdminBackupZip();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      onNotice('ok', `Downloaded full data backup: ${filename}`);
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Backup download failed');
    } finally {
      setBackupBusy(false);
    }
  };

  return (
    <div className="max-w-xl space-y-4">
      <div className="flex items-start gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
          <Archive className="h-5 w-5" />
        </div>
        <div>
          <h3 className="text-sm font-bold text-slate-900">Full Data Directory Backup</h3>
          <p className="mt-1 text-xs leading-relaxed text-slate-500">
            Download a consistent `.zip` archive of the entire `data/` volume (`app.db`, all persistent DuckDB profiles, uploaded source files, dashboards, and assets).
          </p>
        </div>
      </div>
      <button
        type="button"
        disabled={backupBusy}
        onClick={handleDownloadBackup}
        className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
      >
        <Download className="h-4 w-4" />
        {backupBusy ? 'Preparing Zip Backup...' : 'Download Data Backup (.zip)'}
      </button>
    </div>
  );
};
