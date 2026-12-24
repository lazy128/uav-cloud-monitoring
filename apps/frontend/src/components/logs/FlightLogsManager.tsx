import { useEffect, useState } from "react";
import { Archive, Download, Eye, FileSpreadsheet, X } from "lucide-react";
import { archiveFlightLog, fetchLogContent, fetchLogs } from "../../api/client";
import type { ArchiveLogContent, ArchiveLogItem, UAVRecord } from "../../types/uav";
import { pointsToCsv } from "../../utils/csv";
import { formatBytes, formatIsoDate } from "../../utils/format";
import { normalizePoints } from "../../utils/normalize";

interface FlightLogsManagerProps {
  uavs: UAVRecord[];
}

function triggerDownload(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function FlightLogsManager({ uavs }: FlightLogsManagerProps) {
  const [selectedUav, setSelectedUav] = useState("");
  const [logs, setLogs] = useState<ArchiveLogItem[]>([]);
  const [archiving, setArchiving] = useState(false);
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [previewName, setPreviewName] = useState<string | null>(null);
  const [previewData, setPreviewData] = useState<ArchiveLogContent | null>(null);
  const [busyFile, setBusyFile] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedUav && uavs.length > 0) {
      setSelectedUav(uavs[0].uav_id);
    }
  }, [uavs, selectedUav]);

  const loadLogs = () => {
    fetchLogs()
      .then((res) => setLogs(res.logs ?? []))
      .catch((err) =>
        setNotice({
          kind: "err",
          text: err instanceof Error ? err.message : "Không tải được danh sách MinIO",
        }),
      );
  };

  useEffect(() => {
    loadLogs();
  }, []);

  async function handleArchive() {
    if (!selectedUav) return;
    setArchiving(true);
    setNotice(null);
    try {
      const res = await archiveFlightLog(selectedUav);
      setNotice({
        kind: "ok",
        text: `Đã lưu ${res.filename} (${res.points_count} điểm · ${res.source})`,
      });
      loadLogs();
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof Error ? err.message : "Lưu nhật ký thất bại",
      });
    } finally {
      setArchiving(false);
    }
  }

  async function handleExport(filename: string, format: "json" | "csv") {
    setBusyFile(filename);
    try {
      const data = await fetchLogContent(filename);
      if (format === "json") {
        triggerDownload(filename, JSON.stringify(data, null, 2), "application/json");
      } else {
        const csvName = `${filename.replace(/\.json$/i, "")}.csv`;
        triggerDownload(csvName, pointsToCsv(normalizePoints(data)), "text/csv;charset=utf-8");
      }
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof Error ? err.message : "Không tải được tệp",
      });
    } finally {
      setBusyFile(null);
    }
  }

  async function handlePreview(filename: string) {
    setBusyFile(filename);
    try {
      const data = await fetchLogContent(filename);
      setPreviewName(filename);
      setPreviewData(data);
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof Error ? err.message : "Không đọc được tệp",
      });
    } finally {
      setBusyFile(null);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#223d5b] bg-[#11243a]/90 p-4">
        <div className="flex items-center gap-2">
          <select
            value={selectedUav}
            onChange={(e) => setSelectedUav(e.target.value)}
            disabled={uavs.length === 0}
            className="rounded-lg border border-[#223d5b] bg-[#081421] px-3 py-1.5 text-xs text-[#e8f3ff] disabled:opacity-50"
          >
            {uavs.length === 0 ? (
              <option value="">Không có UAV</option>
            ) : (
              uavs.map((u) => (
                <option key={u.uav_id} value={u.uav_id}>
                  {u.uav_id}
                </option>
              ))
            )}
          </select>

          <button
            type="button"
            disabled={!selectedUav || archiving}
            onClick={() => void handleArchive()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#1687ff] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[#147af3] disabled:opacity-40"
          >
            <Archive className="h-3.5 w-3.5" />
            {archiving ? "Đang lưu..." : "Lưu lên MinIO"}
          </button>
        </div>

        {notice && (
          <div
            className={`rounded-lg px-3 py-1.5 text-xs ${
              notice.kind === "ok"
                ? "border border-[#22dd94]/35 bg-[#22dd94]/10 text-[#22dd94]"
                : "border border-[#fa5364]/35 bg-[#fa5364]/10 text-[#fa5364]"
            }`}
          >
            {notice.text}
          </div>
        )}
      </div>

      <div className="rounded-xl border border-[#223d5b] bg-[#11243a]/90 p-4">
        <div className="mb-3 text-xs font-bold uppercase tracking-wider text-[#e8f3ff]">
          Kho nhật ký MinIO ({logs.length})
        </div>

        {logs.length === 0 ? (
          <div className="rounded-lg bg-[#081421]/60 p-4 text-center text-xs text-[#97b1cc]">
            Chưa có nhật ký nào được lưu.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#223d5b] text-[10px] uppercase tracking-wider text-[#97b1cc]">
                  <th className="py-2 pr-3">Tên tệp</th>
                  <th className="py-2 pr-3">Thời gian</th>
                  <th className="py-2 pr-3 text-right">Kích thước</th>
                  <th className="py-2 text-right">Thao tác</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#192a42]">
                {logs.map((item) => {
                  const disabled = busyFile === item.filename;
                  return (
                    <tr key={item.filename} className="hover:bg-[#17304d]/50">
                      <td className="py-2 pr-3 font-medium text-[#e8f3ff]">{item.filename}</td>
                      <td className="py-2 pr-3 text-[#b6cbe7]">{formatIsoDate(item.last_modified)}</td>
                      <td className="py-2 pr-3 text-right text-[#b6cbe7]">{formatBytes(item.size_bytes)}</td>
                      <td className="py-2 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={disabled}
                            onClick={() => void handleExport(item.filename, "json")}
                            className="inline-flex items-center gap-1 rounded border border-[#223d5b] bg-[#081421] px-2 py-1 text-[11px] text-[#e8f3ff] hover:border-[#1687ff] disabled:opacity-40"
                          >
                            <Download className="h-3 w-3" />
                            JSON
                          </button>
                          <button
                            type="button"
                            disabled={disabled}
                            onClick={() => void handleExport(item.filename, "csv")}
                            className="inline-flex items-center gap-1 rounded border border-[#223d5b] bg-[#081421] px-2 py-1 text-[11px] text-[#e8f3ff] hover:border-[#1687ff] disabled:opacity-40"
                          >
                            <FileSpreadsheet className="h-3 w-3" />
                            CSV
                          </button>
                          <button
                            type="button"
                            disabled={disabled}
                            onClick={() => void handlePreview(item.filename)}
                            className="inline-flex items-center gap-1 rounded border border-[#223d5b] bg-[#081421] px-2 py-1 text-[11px] text-[#e8f3ff] hover:border-[#1687ff] disabled:opacity-40"
                          >
                            <Eye className="h-3 w-3" />
                            Xem
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {previewName && previewData && (
        <div className="rounded-xl border border-[#223d5b] bg-[#081421] p-4">
          <div className="mb-2 flex items-center justify-between text-xs">
            <span className="font-bold text-[#e8f3ff]">{previewName}</span>
            <button
              type="button"
              onClick={() => {
                setPreviewName(null);
                setPreviewData(null);
              }}
              className="rounded p-1 text-[#97b1cc] hover:bg-[#11243a] hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <pre className="max-h-72 overflow-auto text-[11px] text-[#b6cbe7]">
            {JSON.stringify(previewData, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
