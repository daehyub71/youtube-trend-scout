// 유튜브 미리보기 그림 주소. 그림은 유튜브 서버에서 불러온다(SPEC N2, 우리가 저장하지 않는다).

/** 미리보기 그림 크기 이름(유튜브 제공 규격). */
export type ThumbSize = "default" | "mqdefault" | "hqdefault" | "sddefault";

/**
 * 영상 미리보기 그림 주소를 만든다.
 *
 * @param videoId 유튜브 영상 id.
 * @param size 그림 크기 이름. 기본은 mqdefault(320×180).
 * @returns https://i.ytimg.com/vi/<id>/<size>.jpg
 */
export function thumbUrl(videoId: string, size: ThumbSize = "mqdefault"): string {
  return `https://i.ytimg.com/vi/${videoId}/${size}.jpg`;
}
