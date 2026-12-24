export function MapLegend() {
  return (
    <div className="flex flex-wrap items-center gap-4 text-[11px] text-[#97b1cc]">
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2.5 w-2.5 rounded-full bg-[#22dd94]" />
        An toàn
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2.5 w-2.5 rounded-full bg-[#fa5364]" />
        Cảnh báo
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2.5 w-2.5 rounded-full bg-[#efb32a]" />
        Mất cập nhật
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-0.5 w-4 bg-[#58d7ed]" />
        Vệt bay
      </span>
    </div>
  );
}
