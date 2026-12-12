// 用法: winshot <pid> <输出.png>  —— 截取指定进程的主窗口（不截整个屏幕）
import Foundation
import CoreGraphics
let pid = Int32(CommandLine.arguments[1])!
let out = CommandLine.arguments[2]
let list = CGWindowListCopyWindowInfo(.optionAll, kCGNullWindowID) as! [[String: Any]]
guard let w = list.first(where: { ($0[kCGWindowOwnerPID as String] as? Int32) == pid && ($0[kCGWindowLayer as String] as? Int) == 0 }),
      let num = w[kCGWindowNumber as String] as? Int else { print("no window"); exit(1) }
let p = Process(); p.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
p.arguments = ["-x", "-o", "-l", String(num), out]; try! p.run(); p.waitUntilExit()
print("window \(num) -> \(out)")
