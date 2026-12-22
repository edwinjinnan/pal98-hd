export interface PakStatus {
  installed: boolean;   // files/game + files/hd2d/.installed are ready
  version: string;      // installed pack version
  pending: string;      // a .pal98pak sitting in files/ (pushed with hdc): imported automatically
}
export interface PakProgress {
  stage: number;        // 0 reading the pack, 1 converting, 2 finished
  done: number;
  total: number;
  finished: boolean;
  failed: number;
  message: string;
}
export const status: (filesDir: string) => PakStatus;
export const installFd: (fd: number, filesDir: string) => boolean;
export const installPath: (path: string, filesDir: string) => boolean;
export const padKey: (keyCode: number, down: boolean) => void;
export const progress: () => PakProgress;
