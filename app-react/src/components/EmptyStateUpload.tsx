import React, { useState, useRef } from 'react';
import {
  UploadCloud,
  FileSpreadsheet,
  Sparkles,
  AlertCircle,
  ArrowRight,
  FileJson,
  CheckCircle2,
} from 'lucide-react';
import {
  uploadSpreadsheet,
  inspectSpreadsheet,
  getStagedSheet,
  confirmStagedUpload,
  cancelStagedUpload,
  loadDemoDataset,
  importDashboardConfig,
} from '../services/api';
import type { SheetInspectionResponse } from '../services/api';
import { SmartImportModal } from './SmartImportModal';

interface EmptyStateUploadProps {
  onDataLoaded: () => void;
}

export const EmptyStateUpload: React.FC<EmptyStateUploadProps> = ({ onDataLoaded }) => {
  const [isDragging, setIsDragging] = useState(false);
  const [headerOffset, setHeaderOffset] = useState<number>(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [jsonNotice, setJsonNotice] = useState<string | null>(null);
  const [pendingInspection, setPendingInspection] = useState<SheetInspectionResponse | null>(null);
  const [confirmingImport, setConfirmingImport] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const jsonInputRef = useRef<HTMLInputElement>(null);

  const handleFile = async (file: File) => {
    setLoading(true);
    setError(null);
    try {
      if (headerOffset === 0) {
        const inspection = await inspectSpreadsheet(file, 'replace');
        if (inspection.is_messy_or_matrix || inspection.sheets.length > 1) {
          setPendingInspection(inspection);
          return;
        }
        await confirmStagedUpload({
          staging_id: inspection.staging_id,
          strategy: 'raw',
          mode: 'replace',
        });
        onDataLoaded();
      } else {
        await uploadSpreadsheet(file, headerOffset);
        onDataLoaded();
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Upload failed');
    } finally {
      setLoading(false);
    }
  };

  const handleSwitchSheet = async (sheetName: string) => {
    if (!pendingInspection) return;
    try {
      const updated = await getStagedSheet(pendingInspection.staging_id, sheetName);
      setPendingInspection(updated);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to load sheet tab');
    }
  };

  const handleConfirmSmartImport = async (strategy: 'cleaned' | 'raw' | 'all_sheets', selectedTables: string[]) => {
    if (!pendingInspection) return;
    setConfirmingImport(true);
    setError(null);
    try {
      await confirmStagedUpload({
        staging_id: pendingInspection.staging_id,
        strategy,
        selected_tables: selectedTables,
        mode: 'replace',
      });
      setPendingInspection(null);
      onDataLoaded();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to import tables');
    } finally {
      setConfirmingImport(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      handleFile(e.dataTransfer.files[0]);
    }
  };

  const handleDemoClick = async () => {
    setLoading(true);
    setError(null);
    try {
      await loadDemoDataset();
      onDataLoaded();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Demo dataset loading failed');
    } finally {
      setLoading(false);
    }
  };

  const handleJsonUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    try {
      const text = await file.text();
      const config = JSON.parse(text);
      await importDashboardConfig(config);
      setJsonNotice(`Blueprint "${config.title || 'Custom Dashboard'}" active! Upload your spreadsheet to view.`);
    } catch (err: unknown) {
      setError(`Invalid dashboard.json: ${err instanceof Error ? err.message : 'Unknown error'}`);
    } finally {
      if (jsonInputRef.current) {
        jsonInputRef.current.value = '';
      }
    }
  };

  return (
    <div className="w-full flex flex-col items-center justify-center py-12 px-4">
      <div className="max-w-2xl w-full bg-white rounded-2xl border border-slate-200/80 shadow-sm p-10 flex flex-col items-center text-center">
        {/* Upload Icon */}
        <div className="w-16 h-16 rounded-2xl bg-blue-50 border border-blue-100 flex items-center justify-center text-blue-600 mb-6">
          <UploadCloud className="w-8 h-8" />
        </div>

        <h2 className="text-2xl font-bold text-slate-900 tracking-tight mb-2">
          Upload Spreadsheet to Begin
        </h2>
        <p className="text-slate-500 text-sm max-w-md mb-6 leading-relaxed">
          Drag and drop your Excel (.xlsx) or CSV file. <strong className="text-slate-700">datai</strong> automatically detects headers, audits quality via <code className="text-blue-600 bg-blue-50 px-1.5 py-0.5 rounded text-xs font-mono">__is_valid_audit</code>, and runs in-memory DuckDB queries.
        </p>

        {jsonNotice && (
          <div className="mb-4 flex items-center gap-2 text-xs font-semibold text-emerald-800 bg-emerald-50 border border-emerald-200 px-3.5 py-2 rounded-xl w-full text-left">
            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
            <span>{jsonNotice}</span>
          </div>
        )}

        {/* Drop Zone */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          onClick={() => fileInputRef.current?.click()}
          className={`w-full border-2 border-dashed rounded-xl p-8 flex flex-col items-center justify-center cursor-pointer transition-colors duration-200 ${
            isDragging
              ? 'border-blue-500 bg-blue-50/50'
              : 'border-slate-200 hover:border-blue-400 bg-slate-50/50 hover:bg-slate-50'
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,.xlsx,.xls"
            className="hidden"
            onChange={(e) => {
              if (e.target.files && e.target.files.length > 0) {
                handleFile(e.target.files[0]);
              }
            }}
          />
          <FileSpreadsheet className="w-10 h-10 text-slate-400 mb-3" />
          <p className="text-sm font-semibold text-slate-700 mb-1">
            {loading ? 'Processing dataset...' : 'Click to browse or drop file here'}
          </p>
          <p className="text-xs text-slate-400">Supports .CSV, .XLSX, .XLS up to 200MB</p>
        </div>

        {/* Offset configuration */}
        <div className="flex items-center gap-3 mt-5 text-xs text-slate-600 bg-slate-100/70 px-4 py-2 rounded-lg border border-slate-200">
          <label htmlFor="header-offset" className="font-medium text-slate-700">
            Header Row Offset:
          </label>
          <input
            id="header-offset"
            type="number"
            min={0}
            max={50}
            value={headerOffset}
            onChange={(e) => setHeaderOffset(Math.max(0, parseInt(e.target.value) || 0))}
            className="w-16 px-2 py-1 bg-white border border-slate-300 rounded text-center text-xs font-semibold text-slate-800 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          <span className="text-slate-400">Auto-detected if 0</span>
        </div>

        {/* Error notification */}
        {error && (
          <div className="mt-4 flex items-center gap-2 text-xs font-medium text-red-600 bg-red-50 border border-red-200 px-3 py-2 rounded-lg w-full text-left">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <div className="mt-6 flex items-center gap-4 w-full">
          <div className="h-px bg-slate-200 flex-1" />
          <span className="text-xs font-medium text-slate-400 uppercase tracking-wider">or load blueprint / demo</span>
          <div className="h-px bg-slate-200 flex-1" />
        </div>

        <div className="grid grid-cols-2 gap-3 mt-4 w-full">
          {/* Upload dashboard.json button */}
          <label className="py-2.5 px-3 rounded-xl border border-slate-200 hover:border-blue-400 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold flex items-center justify-center gap-2 transition-all shadow-2xs cursor-pointer">
            <FileJson className="w-4 h-4 text-blue-600" />
            <span>Upload dashboard.json</span>
            <input
              ref={jsonInputRef}
              type="file"
              accept=".json"
              className="hidden"
              onChange={handleJsonUpload}
            />
          </label>

          {/* Demo Dataset Action */}
          <button
            onClick={handleDemoClick}
            disabled={loading}
            className="py-2.5 px-3 rounded-xl border border-slate-200 hover:border-blue-400 bg-white hover:bg-blue-50/40 text-slate-700 hover:text-blue-600 text-xs font-semibold flex items-center justify-center gap-2 transition-all shadow-2xs cursor-pointer"
          >
            <Sparkles className="w-4 h-4 text-blue-600" />
            <span>Load Q3 Demo (1,438 rows)</span>
            <ArrowRight className="w-3.5 h-3.5 ml-0.5 opacity-70" />
          </button>
        </div>
      </div>

      {pendingInspection && (
        <SmartImportModal
          inspection={pendingInspection}
          isSubmitting={confirmingImport}
          onSwitchSheet={handleSwitchSheet}
          onConfirm={handleConfirmSmartImport}
          onCancel={() => {
            cancelStagedUpload(pendingInspection.staging_id);
            setPendingInspection(null);
          }}
        />
      )}
    </div>
  );
};
