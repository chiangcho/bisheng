import { useState } from "react";

const STORAGE_KEY = "bisheng:embed";

function readQueryFlag() {
    if (typeof window === "undefined") return false;
    const value = new URLSearchParams(window.location.search).get("embed");
    return value === "1" || value === "true";
}

function readStoredFlag() {
    try {
        return window.sessionStorage.getItem(STORAGE_KEY) === "1";
    } catch {
        // 隐私模式下 sessionStorage 不可用，退化为按 query 判定。
        return false;
    }
}

let cached: boolean | undefined;

/**
 * 内嵌模式：首次由 ?embed=1 开启，写入 sessionStorage 后跨内部路由保持，
 * 因此 iframe 内跳转到 /filelib/{id} 再刷新也不会恢复完整外壳。
 */
export function isEmbedMode(): boolean {
    if (cached !== undefined) return cached;
    cached = readStoredFlag();
    if (!cached && readQueryFlag()) {
        cached = true;
        try {
            window.sessionStorage.setItem(STORAGE_KEY, "1");
        } catch {
            // 忽略存储失败：本次渲染仍然按内嵌处理。
        }
    }
    return cached;
}

export function useEmbedMode(): boolean {
    const [embed] = useState(isEmbedMode);
    return embed;
}
